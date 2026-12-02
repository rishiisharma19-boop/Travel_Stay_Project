"""Import accommodation CSV rows without ambiguous city-only mapping.

Usage: python scripts/import_stays.py data/raw/new_stays.csv
The importer never overwrites existing stays and preserves unresolved locations.
"""

from __future__ import annotations
import argparse
import hashlib
import re
import sqlite3
import unicodedata
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "travel_stay.db"


def norm(value):
    """Normalize text before comparing city and property names."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def val(row, *keys):
    """Return the first non-empty value found in a CSV row."""
    for key in keys:
        if key in row and pd.notna(row[key]) and str(row[key]).strip():
            return row[key]
    return None


def stable_id(city, state, country):
    """Create a repeatable ID for a destination not yet in the database."""
    return (
        "dest_"
        + hashlib.sha1(f"{norm(city)}|{norm(state)}|{norm(country)}".encode()).hexdigest()[:16]
    )


def main():
    """Read a CSV and safely add new stays to the existing database."""
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    args = parser.parse_args()
    source = Path(args.csv)
    if not source.is_absolute():
        source = ROOT / source
    frame = pd.read_csv(source, low_memory=False)
    if (
        not any(k in frame.columns for k in ("property_name", "name"))
        or "city" not in frame.columns
    ):
        raise SystemExit("CSV needs property_name (or name) and city columns.")

    with sqlite3.connect(DB) as con:
        con.execute("PRAGMA foreign_keys=ON")
        columns = {r[1] for r in con.execute("PRAGMA table_info(stays)")}
        if "image_url" not in columns:
            con.execute("ALTER TABLE stays ADD COLUMN image_url TEXT")
        destination_rows = con.execute(
            "SELECT destination_id,city,state,country FROM destinations"
        ).fetchall()
        by_city_state = {}
        by_city = {}
        for did, city, state, country in destination_rows:
            key = (norm(city), norm(state), norm(country))
            by_city_state.setdefault(key, set()).add(did)
            by_city.setdefault((norm(city), norm(country)), set()).add(did)

        existing = set()
        for pid, name, city, address in con.execute(
            "SELECT property_id,property_name,city,address FROM stays"
        ):
            if pid:
                existing.add(("pid", str(pid).strip()))
            existing.add(
                ("fallback", norm(name), norm(city), norm(address)[:60] if address else "")
            )

        added = skipped = unmapped = invalid_coords = 0
        for _, record in frame.iterrows():
            row = record.to_dict()
            name, city = val(row, "property_name", "name"), val(row, "city")
            if not name or not city:
                skipped += 1
                continue
            state = val(row, "state")
            country = val(row, "country") or "India"
            address = val(row, "address")
            raw_id = val(row, "property_id", "id", "osm_id")
            key = (
                ("pid", str(raw_id).strip())
                if raw_id is not None
                else ("fallback", norm(name), norm(city), norm(address)[:60] if address else "")
            )
            if key in existing:
                skipped += 1
                continue

            match_key = (norm(city), norm(state), norm(country))
            matches = by_city_state.get(match_key, set()) if state else set()
            if len(matches) == 1:
                destination_id = next(iter(matches))
                mapping_status = "csv_exact_city_state"
            elif len(matches) > 1:
                destination_id = None
                mapping_status = "csv_ambiguous_city_state"
            else:
                city_matches = by_city.get((norm(city), norm(country)), set())
                if not state and len(city_matches) == 1:
                    destination_id = next(iter(city_matches))
                    mapping_status = "csv_unique_city"
                elif state:
                    # A genuinely new city with a supplied state gets its own canonical row.
                    destination_id = stable_id(city, state, country)
                    con.execute(
                        """INSERT OR IGNORE INTO destinations(destination_id,city,state,country)
                           VALUES(?,?,?,?)""",
                        (destination_id, str(city), str(state), str(country)),
                    )
                    mapping_status = "csv_new_city"
                    by_city_state.setdefault(match_key, set()).add(destination_id)
                else:
                    destination_id = None
                    mapping_status = "unmatched_city"
            if destination_id is None:
                unmapped += 1

            def number(*keys):
                value = val(row, *keys)
                try:
                    return float(value) if value is not None else None
                except (ValueError, TypeError):
                    return None

            lat, lon = number("latitude", "lat"), number("longitude", "lon", "lng")
            if lat is not None and not -90 <= lat <= 90:
                lat = None
                lon = None
                invalid_coords += 1
            elif lon is not None and not -180 <= lon <= 180:
                lat = None
                lon = None
                invalid_coords += 1
            elif (lat is None) != (lon is None):
                lat = None
                lon = None
            facilities = val(row, "hotel_facilities", "amenities", "facilities")
            text = str(facilities or "").casefold()
            flags = [
                int(bool(re.search(pattern, text)))
                for pattern in (
                    r"wi\s*fi",
                    r"parking",
                    r"restaurant",
                    r"pool",
                    r"air conditioning|a/c",
                )
            ]
            record_key = (
                "import:"
                + hashlib.sha1(
                    (
                        str(raw_id or "")
                        + "|"
                        + norm(name)
                        + "|"
                        + norm(city)
                        + "|"
                        + norm(address)
                    ).encode()
                ).hexdigest()
            )
            con.execute(
                """INSERT OR IGNORE INTO stays(
                record_key,property_id,property_name,destination_id,city,state,country,mapping_status,
                property_type,hotel_brand,hotel_stars,review_rating,review_count,cleanliness_rating,
                room_type,room_count,hotel_description,hotel_facilities,has_wifi,has_parking,
                has_restaurant,has_pool,has_air_conditioning,latitude,longitude,address,pageurl,image_url
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    record_key,
                    str(raw_id) if raw_id is not None else None,
                    str(name),
                    destination_id,
                    str(city),
                    state,
                    str(country),
                    mapping_status,
                    val(row, "property_type", "type"),
                    val(row, "hotel_brand", "brand"),
                    number("hotel_stars", "stars"),
                    number("review_rating", "rating"),
                    number("review_count", "reviews"),
                    number("cleanliness_rating"),
                    val(row, "room_type"),
                    number("room_count"),
                    val(row, "hotel_description", "description"),
                    facilities,
                    *flags,
                    lat,
                    lon,
                    address,
                    val(row, "pageurl", "url", "website"),
                    val(row, "image_url", "image"),
                ),
            )
            if con.execute("SELECT changes()").fetchone()[0]:
                added += 1
                existing.add(key)
        con.commit()
    print(
        f"Import complete: {added} added, {skipped} duplicates/invalid rows skipped, "
        f"{unmapped} unmapped, {invalid_coords} invalid coordinate values ignored."
    )


if __name__ == "__main__":
    main()
