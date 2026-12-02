"""Safe Roamly database maintenance. Creates a backup before modifying the DB."""

from __future__ import annotations
import hashlib
import re
import shutil
import sqlite3
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "travel_stay.db"


def norm(value):
    """Normalize location text for safe database matching."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def stable_id(city, state, country):
    """Build a consistent destination ID from its full location."""
    return (
        "dest_"
        + hashlib.sha1(f"{norm(city)}|{norm(state)}|{norm(country)}".encode()).hexdigest()[:16]
    )


def main():
    """Back up the database, then repair only missing destination links."""
    if not DB.exists():
        raise SystemExit(f"Database not found: {DB}")
    backup = DB.with_suffix(".before_repair.db")
    if not backup.exists():
        shutil.copy2(DB, backup)
    with sqlite3.connect(DB) as con:
        con.execute("PRAGMA foreign_keys=ON")
        cols = {r[1] for r in con.execute("PRAGMA table_info(stays)")}
        if "image_url" not in cols:
            con.execute("ALTER TABLE stays ADD COLUMN image_url TEXT")
        # Ensure support tables exist before creating indexes.
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS places (
              place_id INTEGER PRIMARY KEY AUTOINCREMENT, osm_type TEXT NOT NULL, osm_id TEXT NOT NULL,
              name TEXT NOT NULL, category TEXT, city TEXT NOT NULL, state TEXT, country TEXT DEFAULT 'India',
              latitude REAL, longitude REAL, tags_json TEXT, source TEXT DEFAULT 'OpenStreetMap',
              updated_at TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(osm_type,osm_id)
            );
            CREATE TABLE IF NOT EXISTS stay_place_distances (
              stay_id INTEGER NOT NULL, place_id INTEGER NOT NULL, distance_km REAL NOT NULL,
              calculated_at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(stay_id,place_id),
              FOREIGN KEY(stay_id) REFERENCES stays(stay_id), FOREIGN KEY(place_id) REFERENCES places(place_id)
            );
        """
        )
        # Repair missing destination master IDs without rewriting any existing ID.
        for did, city, state, country in con.execute(
            "SELECT destination_id,city,state,country FROM destinations"
        ).fetchall():
            if did is None or not str(did).strip():
                base = stable_id(city, state, country)
                candidate, suffix = base, 1
                while con.execute(
                    "SELECT 1 FROM destinations WHERE destination_id=?", (candidate,)
                ).fetchone():
                    candidate = f"{base}_{suffix}"
                    suffix += 1
                con.execute(
                    "UPDATE destinations SET destination_id=? WHERE city IS ? AND state IS ? AND country IS ? AND destination_id IS NULL",
                    (candidate, city, state, country),
                )
        # Build a lookup using the full location key. Existing duplicates are retained,
        # but the first non-null ID is selected deterministically for matching stays.
        lookup = {}
        city_lookup = {}
        for did, city, state, country in con.execute(
            "SELECT destination_id,city,state,country FROM destinations WHERE destination_id IS NOT NULL ORDER BY destination_id"
        ):
            key = (norm(city), norm(state), norm(country))
            lookup.setdefault(key, did)
            city_lookup.setdefault((norm(city), norm(country)), set()).add(did)
        stays = con.execute(
            "SELECT stay_id,city,state,country FROM stays WHERE destination_id IS NULL OR destination_id=''"
        ).fetchall()
        mapped_exact = generated = mapped_unique = left_unmapped = 0
        for sid, city, state, country in stays:
            if not norm(city):
                left_unmapped += 1
                continue
            country_value = country or "India"
            if norm(state):
                key = (norm(city), norm(state), norm(country_value))
                did = lookup.get(key)
                if did:
                    status = "repaired_exact_city_state"
                    mapped_exact += 1
                else:
                    did = stable_id(city, state, country_value)
                    # Guard against an unlikely hash collision.
                    if con.execute(
                        "SELECT 1 FROM destinations WHERE destination_id=?", (did,)
                    ).fetchone():
                        did += "_" + str(sid)
                    con.execute(
                        "INSERT INTO destinations(destination_id,city,state,country) VALUES(?,?,?,?)",
                        (did, str(city), str(state), str(country_value)),
                    )
                    lookup[key] = did
                    city_lookup.setdefault((norm(city), norm(country_value)), set()).add(did)
                    status = "generated_city_state"
                    generated += 1
                con.execute(
                    "UPDATE stays SET destination_id=?,mapping_status=? WHERE stay_id=?",
                    (did, status, sid),
                )
            else:
                candidates = city_lookup.get((norm(city), norm(country_value)), set())
                if len(candidates) == 1:
                    did = next(iter(candidates))
                    con.execute(
                        "UPDATE stays SET destination_id=?,mapping_status='repaired_unique_city' WHERE stay_id=?",
                        (did, sid),
                    )
                    mapped_unique += 1
                else:
                    left_unmapped += 1
        con.executescript(
            """
            CREATE INDEX IF NOT EXISTS idx_stays_city_state ON stays(city,state);
            CREATE INDEX IF NOT EXISTS idx_stays_destination ON stays(destination_id);
            CREATE INDEX IF NOT EXISTS idx_stays_property_id ON stays(property_id);
            CREATE INDEX IF NOT EXISTS idx_places_city_name ON places(city,name);
        """
        )
        con.commit()
        print("Database repair complete.")
        print("Backup:", backup)
        print("Exact city/state matches:", mapped_exact)
        print("New locality destinations created:", generated)
        print("Unique city-only matches:", mapped_unique)
        print("Still unmapped (no safe location key):", left_unmapped)
        print("Stays:", con.execute("SELECT COUNT(*) FROM stays").fetchone()[0])
        print("Destinations:", con.execute("SELECT COUNT(*) FROM destinations").fetchone()[0])
        print(
            "Unmapped stays:",
            con.execute("SELECT COUNT(*) FROM stays WHERE destination_id IS NULL").fetchone()[0],
        )
        print("Integrity:", con.execute("PRAGMA integrity_check").fetchone()[0])


if __name__ == "__main__":
    main()
