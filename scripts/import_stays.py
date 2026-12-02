"""Import new accommodation records into the Roamly database.

Example:
    python scripts/import_stays.py data/raw/new_stays.csv

The importer does not overwrite existing properties. It also avoids guessing
when a city name matches more than one destination.
"""

from __future__ import annotations

import argparse
import hashlib
import re
import sqlite3
import unicodedata
from pathlib import Path

import pandas as pd


PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_ROOT / "travel_stay.db"


def normalise_text(value):
    """Make location and property text easier to compare."""
    text = unicodedata.normalize("NFKD", str(value or ""))

    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    text = text.casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def get_value(row, *possible_names):
    """Return the first non-empty value from a list of CSV column names."""
    for column_name in possible_names:
        if column_name not in row:
            continue

        value = row[column_name]

        if pd.notna(value) and str(value).strip():
            return value

    return None


def make_destination_id(city, state, country):
    """Create a stable destination ID from the full location."""
    location_key = (
        f"{normalise_text(city)}|"
        f"{normalise_text(state)}|"
        f"{normalise_text(country)}"
    )

    return "dest_" + hashlib.sha1(location_key.encode()).hexdigest()[:16]


def get_number(row, *possible_names):
    """Read a numeric CSV value, returning None when it is invalid."""
    value = get_value(row, *possible_names)

    if value is None:
        return None

    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def get_existing_property_keys(connection):
    """Build keys for properties that are already stored in the database."""
    existing_keys = set()

    properties = connection.execute(
        """
        SELECT property_id, property_name, city, address
        FROM stays
        """
    )

    for property_id, name, city, address in properties:
        if property_id:
            existing_keys.add(("pid", str(property_id).strip()))

        fallback_key = (
            "fallback",
            normalise_text(name),
            normalise_text(city),
            normalise_text(address)[:60] if address else "",
        )
        existing_keys.add(fallback_key)

    return existing_keys


def build_destination_lookups(connection):
    """Prepare dictionaries for matching cities to destination records."""
    city_state_lookup = {}
    city_lookup = {}

    destination_rows = connection.execute(
        """
        SELECT destination_id, city, state, country
        FROM destinations
        """
    ).fetchall()

    for destination_id, city, state, country in destination_rows:
        full_location_key = (
            normalise_text(city),
            normalise_text(state),
            normalise_text(country),
        )

        city_country_key = (
            normalise_text(city),
            normalise_text(country),
        )

        city_state_lookup.setdefault(full_location_key, set()).add(
            destination_id
        )
        city_lookup.setdefault(city_country_key, set()).add(
            destination_id
        )

    return city_state_lookup, city_lookup


def find_destination(
    connection,
    row,
    city_state_lookup,
    city_lookup,
):
    """Find a safe destination match for one imported property."""
    city = get_value(row, "city")
    state = get_value(row, "state")
    country = get_value(row, "country") or "India"

    full_location_key = (
        normalise_text(city),
        normalise_text(state),
        normalise_text(country),
    )

    matching_destinations = (
        city_state_lookup.get(full_location_key, set())
        if state
        else set()
    )

    if len(matching_destinations) == 1:
        destination_id = next(iter(matching_destinations))
        return destination_id, "csv_exact_city_state"

    if len(matching_destinations) > 1:
        # Do not choose one when the full city/state key is ambiguous.
        return None, "csv_ambiguous_city_state"

    city_country_key = (
        normalise_text(city),
        normalise_text(country),
    )

    city_matches = city_lookup.get(city_country_key, set())

    if not state and len(city_matches) == 1:
        destination_id = next(iter(city_matches))
        return destination_id, "csv_unique_city"

    if state:
        # The CSV contains a state, but this location is not in the master
        # list yet. Create a destination row using the supplied information.
        destination_id = make_destination_id(city, state, country)

        connection.execute(
            """
            INSERT OR IGNORE INTO destinations (
                destination_id, city, state, country
            )
            VALUES (?, ?, ?, ?)
            """,
            (destination_id, str(city), str(state), str(country)),
        )

        city_state_lookup.setdefault(full_location_key, set()).add(
            destination_id
        )
        city_lookup.setdefault(city_country_key, set()).add(
            destination_id
        )

        return destination_id, "csv_new_city"

    return None, "unmatched_city"


def validate_coordinates(row):
    """Read latitude and longitude and reject incomplete or invalid pairs."""
    latitude = get_number(row, "latitude", "lat")
    longitude = get_number(row, "longitude", "lon", "lng")

    if latitude is not None and not -90 <= latitude <= 90:
        return None, None, True

    if longitude is not None and not -180 <= longitude <= 180:
        return None, None, True

    # A location needs both coordinates. Do not keep only half of a pair.
    if (latitude is None) != (longitude is None):
        return None, None, False

    return latitude, longitude, False


def get_amenity_flags(facilities):
    """Return integer flags for the amenities recognised by Roamly."""
    facility_text = str(facilities or "").casefold()

    patterns = [
        r"wi\s*fi",
        r"parking",
        r"restaurant",
        r"pool",
        r"air conditioning|a/c",
    ]

    return [
        int(bool(re.search(pattern, facility_text)))
        for pattern in patterns
    ]


def make_record_key(raw_id, name, city, address):
    """Create an import record key so the same row is not added twice."""
    key_text = (
        str(raw_id or "")
        + "|"
        + normalise_text(name)
        + "|"
        + normalise_text(city)
        + "|"
        + normalise_text(address)
    )

    return "import:" + hashlib.sha1(key_text.encode()).hexdigest()


def insert_stay(connection, row, existing_keys):
    """Insert one property when it is new and has the minimum required data."""
    name = get_value(row, "property_name", "name")
    city = get_value(row, "city")

    if not name or not city:
        return "skipped", False

    state = get_value(row, "state")
    country = get_value(row, "country") or "India"
    address = get_value(row, "address")
    raw_id = get_value(row, "property_id", "id", "osm_id")

    if raw_id is not None:
        property_key = ("pid", str(raw_id).strip())
    else:
        property_key = (
            "fallback",
            normalise_text(name),
            normalise_text(city),
            normalise_text(address)[:60] if address else "",
        )

    if property_key in existing_keys:
        return "skipped", False

    return "ready", {
        "name": name,
        "city": city,
        "state": state,
        "country": country,
        "address": address,
        "raw_id": raw_id,
        "property_key": property_key,
    }


def save_stay(connection, row, property_data, destination_id, mapping_status):
    """Save a new property with its available details and amenity flags."""
    latitude, longitude, invalid_coordinates = validate_coordinates(row)

    facilities = get_value(
        row,
        "hotel_facilities",
        "amenities",
        "facilities",
    )

    amenity_flags = get_amenity_flags(facilities)

    name = property_data["name"]
    city = property_data["city"]
    address = property_data["address"]
    raw_id = property_data["raw_id"]

    record_key = make_record_key(
        raw_id,
        name,
        city,
        address,
    )

    connection.execute(
        """
        INSERT OR IGNORE INTO stays (
            record_key,
            property_id,
            property_name,
            destination_id,
            city,
            state,
            country,
            mapping_status,
            property_type,
            hotel_brand,
            hotel_stars,
            review_rating,
            review_count,
            cleanliness_rating,
            room_type,
            room_count,
            hotel_description,
            hotel_facilities,
            has_wifi,
            has_parking,
            has_restaurant,
            has_pool,
            has_air_conditioning,
            latitude,
            longitude,
            address,
            pageurl,
            image_url
        )
        VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        """,
        (
            record_key,
            str(raw_id) if raw_id is not None else None,
            str(name),
            destination_id,
            str(city),
            property_data["state"],
            str(property_data["country"]),
            mapping_status,
            get_value(row, "property_type", "type"),
            get_value(row, "hotel_brand", "brand"),
            get_number(row, "hotel_stars", "stars"),
            get_number(row, "review_rating", "rating"),
            get_number(row, "review_count", "reviews"),
            get_number(row, "cleanliness_rating"),
            get_value(row, "room_type"),
            get_number(row, "room_count"),
            get_value(row, "hotel_description", "description"),
            facilities,
            *amenity_flags,
            latitude,
            longitude,
            address,
            get_value(row, "pageurl", "url", "website"),
            get_value(row, "image_url", "image"),
        ),
    )

    was_added = connection.execute(
        "SELECT changes()"
    ).fetchone()[0] == 1

    return was_added, invalid_coordinates


def main():
    parser = argparse.ArgumentParser(
        description="Add new accommodation records to the Roamly database."
    )
    parser.add_argument(
        "csv",
        help="Path to the CSV file containing the new accommodation records.",
    )
    arguments = parser.parse_args()

    csv_path = Path(arguments.csv)

    if not csv_path.is_absolute():
        csv_path = PROJECT_ROOT / csv_path

    if not csv_path.exists():
        raise SystemExit(f"CSV file not found: {csv_path}")

    stay_data = pd.read_csv(
        csv_path,
        low_memory=False,
    )

    has_property_name = any(
        column in stay_data.columns
        for column in ("property_name", "name")
    )

    if not has_property_name or "city" not in stay_data.columns:
        raise SystemExit(
            "CSV needs property_name (or name) and city columns."
        )

    added_count = 0
    skipped_count = 0
    unmapped_count = 0
    invalid_coordinate_count = 0

    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("PRAGMA foreign_keys = ON")

        stay_columns = {
            row[1]
            for row in connection.execute("PRAGMA table_info(stays)")
        }

        if "image_url" not in stay_columns:
            connection.execute(
                "ALTER TABLE stays ADD COLUMN image_url TEXT"
            )

        city_state_lookup, city_lookup = build_destination_lookups(
            connection
        )
        existing_keys = get_existing_property_keys(connection)

        for _, csv_record in stay_data.iterrows():
            row = csv_record.to_dict()

            status, property_data = insert_stay(
                connection,
                row,
                existing_keys,
            )

            if status == "skipped":
                skipped_count += 1
                continue

            destination_id, mapping_status = find_destination(
                connection,
                row,
                city_state_lookup,
                city_lookup,
            )

            if destination_id is None:
                unmapped_count += 1

            was_added, invalid_coordinates = save_stay(
                connection,
                row,
                property_data,
                destination_id,
                mapping_status,
            )

            if invalid_coordinates:
                invalid_coordinate_count += 1

            if was_added:
                added_count += 1
                existing_keys.add(property_data["property_key"])
            else:
                skipped_count += 1

        connection.commit()

    print(
        f"Import complete: {added_count} added, "
        f"{skipped_count} duplicates/invalid rows skipped, "
        f"{unmapped_count} unmapped, "
        f"{invalid_coordinate_count} invalid coordinate values ignored."
    )


if __name__ == "__main__":
    main()
