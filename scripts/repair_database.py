"""Safely repair missing destination links in the Roamly database.

A backup is created before any changes are made. This script is for
maintenance and should not be run as part of normal application startup.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import sqlite3
import unicodedata
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_ROOT / "travel_stay.db"


def normalise_text(value):
    """Return a consistent text key for matching locations."""
    text = unicodedata.normalize("NFKD", str(value or ""))

    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    text = text.casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def make_destination_id(city, state, country):
    """Create a stable ID from a complete city, state and country key."""
    location_key = (
        f"{normalise_text(city)}|"
        f"{normalise_text(state)}|"
        f"{normalise_text(country)}"
    )

    return "dest_" + hashlib.sha1(location_key.encode()).hexdigest()[:16]


def create_backup():
    """Create one backup file before the database is changed."""
    backup_path = DATABASE_PATH.with_suffix(".before_repair.db")

    if not backup_path.exists():
        shutil.copy2(DATABASE_PATH, backup_path)

    return backup_path


def create_support_tables(connection):
    """Make sure the OSM tables and useful indexes are available."""
    connection.executescript(
        """
        CREATE TABLE IF NOT EXISTS places (
            place_id INTEGER PRIMARY KEY AUTOINCREMENT,
            osm_type TEXT NOT NULL,
            osm_id TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT,
            city TEXT NOT NULL,
            state TEXT,
            country TEXT DEFAULT 'India',
            latitude REAL,
            longitude REAL,
            tags_json TEXT,
            source TEXT DEFAULT 'OpenStreetMap',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(osm_type, osm_id)
        );

        CREATE TABLE IF NOT EXISTS stay_place_distances (
            stay_id INTEGER NOT NULL,
            place_id INTEGER NOT NULL,
            distance_km REAL NOT NULL,
            calculated_at TEXT DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(stay_id, place_id),
            FOREIGN KEY(stay_id) REFERENCES stays(stay_id),
            FOREIGN KEY(place_id) REFERENCES places(place_id)
        );
        """
    )


def add_missing_image_column(connection):
    """Add the optional image_url field if an older database lacks it."""
    stay_columns = {
        row[1]
        for row in connection.execute("PRAGMA table_info(stays)")
    }

    if "image_url" not in stay_columns:
        connection.execute(
            "ALTER TABLE stays ADD COLUMN image_url TEXT"
        )


def fill_missing_destination_ids(connection):
    """Give destination rows stable IDs without changing existing IDs."""
    destination_rows = connection.execute(
        """
        SELECT destination_id, city, state, country
        FROM destinations
        """
    ).fetchall()

    for destination_id, city, state, country in destination_rows:
        if destination_id is not None and str(destination_id).strip():
            continue

        base_id = make_destination_id(city, state, country)
        candidate_id = base_id
        suffix = 1

        # A suffix is used only if the generated ID already exists.
        while connection.execute(
            "SELECT 1 FROM destinations WHERE destination_id = ?",
            (candidate_id,),
        ).fetchone():
            candidate_id = f"{base_id}_{suffix}"
            suffix += 1

        connection.execute(
            """
            UPDATE destinations
            SET destination_id = ?
            WHERE city IS ?
              AND state IS ?
              AND country IS ?
              AND destination_id IS NULL
            """,
            (candidate_id, city, state, country),
        )


def build_destination_lookup(connection):
    """Build lookup dictionaries using full location keys."""
    location_lookup = {}
    city_lookup = {}

    destination_rows = connection.execute(
        """
        SELECT destination_id, city, state, country
        FROM destinations
        WHERE destination_id IS NOT NULL
        ORDER BY destination_id
        """
    )

    for destination_id, city, state, country in destination_rows:
        full_location_key = (
            normalise_text(city),
            normalise_text(state),
            normalise_text(country),
        )

        location_lookup.setdefault(full_location_key, destination_id)

        city_country_key = (
            normalise_text(city),
            normalise_text(country),
        )

        city_lookup.setdefault(city_country_key, set()).add(destination_id)

    return location_lookup, city_lookup


def repair_stay_mappings(connection, location_lookup, city_lookup):
    """Link stays only when the location key gives a safe match."""
    stays_without_destination = connection.execute(
        """
        SELECT stay_id, city, state, country
        FROM stays
        WHERE destination_id IS NULL OR destination_id = ''
        """
    ).fetchall()

    exact_matches = 0
    generated_destinations = 0
    unique_city_matches = 0
    still_unmapped = 0

    for stay_id, city, state, country in stays_without_destination:
        city_key = normalise_text(city)

        if not city_key:
            still_unmapped += 1
            continue

        country_value = country or "India"

        if normalise_text(state):
            location_key = (
                city_key,
                normalise_text(state),
                normalise_text(country_value),
            )

            destination_id = location_lookup.get(location_key)

            if destination_id:
                mapping_status = "repaired_exact_city_state"
                exact_matches += 1

            else:
                destination_id = make_destination_id(
                    city,
                    state,
                    country_value,
                )

                # Guard against an unlikely ID collision.
                existing_id = connection.execute(
                    """
                    SELECT 1
                    FROM destinations
                    WHERE destination_id = ?
                    """,
                    (destination_id,),
                ).fetchone()

                if existing_id:
                    destination_id += "_" + str(stay_id)

                connection.execute(
                    """
                    INSERT INTO destinations (
                        destination_id, city, state, country
                    )
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        destination_id,
                        str(city),
                        str(state),
                        str(country_value),
                    ),
                )

                location_lookup[location_key] = destination_id

                city_country_key = (
                    city_key,
                    normalise_text(country_value),
                )

                city_lookup.setdefault(city_country_key, set()).add(
                    destination_id
                )

                mapping_status = "generated_city_state"
                generated_destinations += 1

            connection.execute(
                """
                UPDATE stays
                SET destination_id = ?, mapping_status = ?
                WHERE stay_id = ?
                """,
                (destination_id, mapping_status, stay_id),
            )

        else:
            city_country_key = (
                city_key,
                normalise_text(country_value),
            )

            possible_destinations = city_lookup.get(
                city_country_key,
                set(),
            )

            if len(possible_destinations) == 1:
                destination_id = next(iter(possible_destinations))

                connection.execute(
                    """
                    UPDATE stays
                    SET destination_id = ?,
                        mapping_status = 'repaired_unique_city'
                    WHERE stay_id = ?
                    """,
                    (destination_id, stay_id),
                )

                unique_city_matches += 1

            else:
                # More than one possible destination is ambiguous.
                still_unmapped += 1

    return {
        "exact_matches": exact_matches,
        "generated_destinations": generated_destinations,
        "unique_city_matches": unique_city_matches,
        "still_unmapped": still_unmapped,
    }


def create_indexes(connection):
    """Create indexes used by the application searches."""
    connection.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_stays_city_state
            ON stays(city, state);

        CREATE INDEX IF NOT EXISTS idx_stays_destination
            ON stays(destination_id);

        CREATE INDEX IF NOT EXISTS idx_stays_property_id
            ON stays(property_id);

        CREATE INDEX IF NOT EXISTS idx_places_city_name
            ON places(city, name);
        """
    )


def main():
    if not DATABASE_PATH.exists():
        raise SystemExit(f"Database not found: {DATABASE_PATH}")

    backup_path = create_backup()

    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("PRAGMA foreign_keys = ON")

        add_missing_image_column(connection)
        create_support_tables(connection)
        fill_missing_destination_ids(connection)

        location_lookup, city_lookup = build_destination_lookup(connection)

        repair_counts = repair_stay_mappings(
            connection,
            location_lookup,
            city_lookup,
        )

        create_indexes(connection)
        connection.commit()

        stay_count = connection.execute(
            "SELECT COUNT(*) FROM stays"
        ).fetchone()[0]

        destination_count = connection.execute(
            "SELECT COUNT(*) FROM destinations"
        ).fetchone()[0]

        unmapped_count = connection.execute(
            """
            SELECT COUNT(*)
            FROM stays
            WHERE destination_id IS NULL
            """
        ).fetchone()[0]

        integrity_result = connection.execute(
            "PRAGMA integrity_check"
        ).fetchone()[0]

    print("Database repair complete.")
    print("Backup:", backup_path)
    print("Exact city/state matches:", repair_counts["exact_matches"])
    print(
        "New locality destinations created:",
        repair_counts["generated_destinations"],
    )
    print(
        "Unique city-only matches:",
        repair_counts["unique_city_matches"],
    )
    print(
        "Still unmapped (no safe location key):",
        repair_counts["still_unmapped"],
    )
    print("Stays:", stay_count)
    print("Destinations:", destination_count)
    print("Unmapped stays:", unmapped_count)
    print("Integrity:", integrity_result)


if __name__ == "__main__":
    main()
