"""Import nearby places and accommodation data from OpenStreetMap.

The service uses public Nominatim and Overpass endpoints only when a user
requests an import. Results are cached locally to avoid repeated requests.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from pathlib import Path

import requests


# Project folders and database locations.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = PROJECT_ROOT / "travel_stay.db"
CACHE_FOLDER = PROJECT_ROOT / "data" / "osm_cache"

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"

REQUEST_HEADERS = {
    "User-Agent": (
        "RoamlyTravelAssistant/1.0 "
        "(educational project; contact: project-maintainer)"
    )
}


# City coordinates are stored here so common destinations do not need
# a geocoding request every time the user imports nearby places.
CITY_CENTRES = {
    "ujjain": (23.1828, 75.7772),
    "varanasi": (25.3176, 82.9739),
    "haridwar": (29.9457, 78.1642),
    "rishikesh": (30.0869, 78.2676),
    "ayodhya": (26.7922, 82.1998),
    "mathura": (27.4924, 77.6737),
    "vrindavan": (27.5810, 77.7000),
    "jaipur": (26.9124, 75.7873),
    "agra": (27.1767, 78.0081),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "greater noida": (28.4744, 77.5040),
    "manali": (32.2396, 77.1887),
    "shimla": (31.1048, 77.1734),
    "amritsar": (31.6340, 74.8723),
    "puri": (19.8135, 85.8312),
    "tirupati": (13.6288, 79.4192),
    "dwarka": (22.2442, 68.9685),
    "ooty": (11.4102, 76.6950),
    "goa": (15.4909, 73.8278),
}


def normalise_city_name(city: str) -> str:
    """Return a simple lowercase city key for matching."""
    return re.sub(r"[^a-z0-9 ]", "", city.casefold()).strip()


def init_tables(db=DATABASE_PATH):
    """Create the tables used by the OpenStreetMap feature."""
    with sqlite3.connect(db) as connection:
        connection.execute(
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
            )
            """
        )

        connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_places_city ON places(city)"
        )

        # Older databases may not have this optional image column yet.
        try:
            stay_columns = {
                row[1]
                for row in connection.execute("PRAGMA table_info(stays)")
            }

            if "image_url" not in stay_columns:
                connection.execute(
                    "ALTER TABLE stays ADD COLUMN image_url TEXT"
                )
        except sqlite3.OperationalError:
            # The stays table may not exist in a new or empty database.
            pass

        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS stay_place_distances (
                stay_id INTEGER NOT NULL,
                place_id INTEGER NOT NULL,
                distance_km REAL NOT NULL,
                calculated_at TEXT DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY(stay_id, place_id),
                FOREIGN KEY(stay_id) REFERENCES stays(stay_id),
                FOREIGN KEY(place_id) REFERENCES places(place_id)
            )
            """
        )


def get_city_centre(city: str):
    """Find a city's coordinates, using saved coordinates when available."""
    city_key = normalise_city_name(city)

    if city_key in CITY_CENTRES:
        return CITY_CENTRES[city_key]

    # Unknown cities are looked up only when the user requests an import.
    # Autocomplete does not call this function.
    CACHE_FOLDER.mkdir(parents=True, exist_ok=True)

    geocoded_file = CACHE_FOLDER / "geocoded_city_centres.json"

    if geocoded_file.exists():
        cached_cities = json.loads(
            geocoded_file.read_text(encoding="utf-8")
        )
    else:
        cached_cities = {}

    if city_key in cached_cities:
        return tuple(cached_cities[city_key])

    response = requests.get(
        NOMINATIM_URL,
        params={
            "city": city,
            "country": "India",
            "format": "jsonv2",
            "limit": 1,
        },
        headers=REQUEST_HEADERS,
        timeout=20,
    )
    response.raise_for_status()

    results = response.json()

    if not results:
        raise ValueError(
            f"Could not find a city centre for {city!r}. "
            "Add verified coordinates to CITY_CENTRES."
        )

    coordinates = (
        float(results[0]["lat"]),
        float(results[0]["lon"]),
    )

    cached_cities[city_key] = coordinates
    geocoded_file.write_text(
        json.dumps(cached_cities),
        encoding="utf-8",
    )

    return coordinates


def get_cache_file(city: str) -> Path:
    """Return the JSON cache path for one city."""
    safe_name = re.sub(
        r"[^a-z0-9]+",
        "_",
        city.casefold(),
    ).strip("_")

    return CACHE_FOLDER / f"{safe_name}.json"


def build_overpass_query(centres, radius_m: int) -> str:
    """Build a query for attractions, places of worship and places to stay."""
    query_blocks = []

    for latitude, longitude in centres:
        block = f"""
            node["amenity"="place_of_worship"](around:{radius_m},{latitude},{longitude});
            way["amenity"="place_of_worship"](around:{radius_m},{latitude},{longitude});
            relation["amenity"="place_of_worship"](around:{radius_m},{latitude},{longitude});

            node["tourism"~"attraction|museum|viewpoint|zoo|theme_park|hotel|hostel|guest_house|apartment|motel|chalet|camp_site"](around:{radius_m},{latitude},{longitude});
            way["tourism"~"attraction|museum|viewpoint|zoo|theme_park|hotel|hostel|guest_house|apartment|motel|chalet|camp_site"](around:{radius_m},{latitude},{longitude});
            relation["tourism"~"attraction|museum|viewpoint|zoo|theme_park|hotel|hostel|guest_house|apartment|motel|chalet|camp_site"](around:{radius_m},{latitude},{longitude});

            node["natural"="beach"](around:{radius_m},{latitude},{longitude});
            way["natural"="beach"](around:{radius_m},{latitude},{longitude});

            node["leisure"="park"](around:{radius_m},{latitude},{longitude});
            way["leisure"="park"](around:{radius_m},{latitude},{longitude});
        """
        query_blocks.append(block)

    return (
        "[out:json][timeout:90];(\n"
        + "\n".join(query_blocks)
        + "\n);out center tags;"
    )


def read_osm_elements(payload, city: str):
    """Convert raw OSM elements into rows that can be saved in SQLite."""
    rows = []

    for element in payload.get("elements", []):
        tags = element.get("tags", {})
        place_name = tags.get("name")

        # Unnamed map objects are not useful in the recommendation interface.
        if not place_name:
            continue

        centre = element.get("center") or {}
        latitude = element.get("lat", centre.get("lat"))
        longitude = element.get("lon", centre.get("lon"))

        if latitude is None or longitude is None:
            continue

        if tags.get("amenity") == "place_of_worship":
            if tags.get("religion") == "hindu":
                category = "temple"
            else:
                category = "place of worship"
        else:
            category = (
                tags.get("tourism")
                or tags.get("historic")
                or tags.get("natural")
                or tags.get("amenity")
                or "attraction"
            )

        rows.append(
            (
                element.get("type"),
                str(element.get("id")),
                place_name,
                category,
                city,
                None,
                "India",
                float(latitude),
                float(longitude),
                json.dumps(tags, ensure_ascii=False),
            )
        )

    return rows


def get_destination_id(connection, city: str, state_name):
    """Find or create the canonical destination row for the imported city."""
    state_key = (state_name or "").casefold()
    city_key = city.casefold()

    destination_id = "dest_" + hashlib.sha1(
        f"{city_key}|{state_key}|india".encode()
    ).hexdigest()[:16]

    connection.execute(
        """
        INSERT INTO destinations(destination_id, city, state, country)
        SELECT ?, ?, ?, 'India'
        WHERE NOT EXISTS (
            SELECT 1
            FROM destinations
            WHERE lower(city) = lower(?)
              AND lower(country) = 'india'
        )
        """,
        (destination_id, city, state_name, city),
    )

    connection.execute(
        """
        UPDATE destinations
        SET destination_id = ?
        WHERE lower(city) = lower(?)
          AND lower(country) = 'india'
          AND (destination_id IS NULL OR destination_id = '')
        """,
        (destination_id, city),
    )

    destination_row = connection.execute(
        """
        SELECT destination_id
        FROM destinations
        WHERE lower(city) = lower(?)
          AND lower(country) = 'india'
          AND destination_id IS NOT NULL
        LIMIT 1
        """,
        (city,),
    ).fetchone()

    if destination_row:
        return destination_row[0]

    return destination_id


def save_places_and_stays(rows, city: str, db):
    """Save map places and add newly found accommodation to the stays table."""
    with sqlite3.connect(db) as connection:
        connection.execute("PRAGMA foreign_keys = ON")

        if city.casefold() == "goa":
            state_name = "Goa"
        elif city.casefold() == "ooty":
            state_name = "Tamil Nadu"
        else:
            state_name = None

        destination_id = get_destination_id(
            connection,
            city,
            state_name,
        )

        connection.executemany(
            """
            INSERT INTO places (
                osm_type, osm_id, name, category, city, state, country,
                latitude, longitude, tags_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(osm_type, osm_id) DO UPDATE SET
                name = excluded.name,
                category = excluded.category,
                latitude = excluded.latitude,
                longitude = excluded.longitude,
                tags_json = excluded.tags_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            rows,
        )

        accommodation_types = {
            "hotel",
            "hostel",
            "guest_house",
            "apartment",
            "motel",
            "chalet",
            "camp_site",
        }

        imported_count = 0

        for row in rows:
            (
                osm_type,
                osm_id,
                place_name,
                _category,
                _city,
                _state,
                _country,
                latitude,
                longitude,
                tags_json,
            ) = row

            tags = json.loads(tags_json)
            property_type = tags.get("tourism")

            if property_type not in accommodation_types:
                continue

            locality = (
                tags.get("addr:city")
                or tags.get("addr:suburb")
                or tags.get("addr:town")
                or city
            )

            record_key = f"osm:{osm_type}:{osm_id}"
            property_id = f"osm:{osm_type}:{osm_id}"

            facilities = []
            if tags.get("internet_access"):
                facilities.append("internet_access")
            if tags.get("parking"):
                facilities.append("parking")

            connection.execute(
                """
                INSERT OR IGNORE INTO stays (
                    record_key, property_id, property_name, destination_id,
                    city, state, country, mapping_status, property_type,
                    hotel_brand, hotel_stars, review_rating, review_count,
                    cleanliness_rating, room_type, room_count,
                    hotel_description, hotel_facilities, has_wifi,
                    has_parking, has_restaurant, has_pool,
                    has_air_conditioning, latitude, longitude, address,
                    pageurl, image_url
                )
                VALUES (
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                    ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
                )
                """,
                (
                    record_key,
                    property_id,
                    place_name,
                    destination_id,
                    locality,
                    state_name,
                    "India",
                    "osm_imported",
                    property_type,
                    tags.get("brand"),
                    None,
                    None,
                    None,
                    None,
                    None,
                    None,
                    tags.get("description"),
                    ", ".join(facilities),
                    int(tags.get("internet_access") in ("yes", "wlan")),
                    int(tags.get("parking") in ("yes", "private")),
                    int(tags.get("restaurant") in ("yes", "true")),
                    0,
                    int(tags.get("air_conditioning") == "yes"),
                    latitude,
                    longitude,
                    tags.get("addr:full"),
                    f"https://www.openstreetmap.org/{osm_type}/{osm_id}",
                    tags.get("image"),
                ),
            )

            imported_count += connection.execute(
                "SELECT changes()"
            ).fetchone()[0]

    return imported_count


def fetch_city_osm(city, radius_m=8000, refresh=False, db=DATABASE_PATH):
    """Fetch a city's OSM places, use its cache and save results to SQLite."""
    init_tables(db)
    CACHE_FOLDER.mkdir(parents=True, exist_ok=True)

    city_key = normalise_city_name(city)

    # Goa and Ooty need a wider search area than a typical city.
    if radius_m == 8000 and city_key == "goa":
        radius_m = 30000
    elif radius_m == 8000 and city_key == "ooty":
        radius_m = 12000

    cache_file = get_cache_file(city)

    if cache_file.exists() and not refresh:
        payload = json.loads(cache_file.read_text(encoding="utf-8"))
    else:
        latitude, longitude = get_city_centre(city)
        centres = [(latitude, longitude)]

        # Goa covers North Goa and South Goa, so query both areas.
        if city_key == "goa":
            centres = [
                (15.4909, 73.8278),
                (15.2832, 73.9862),
            ]

        query = build_overpass_query(centres, radius_m)

        response = requests.post(
            OVERPASS_URL,
            data={"data": query},
            headers=REQUEST_HEADERS,
            timeout=60,
        )
        response.raise_for_status()

        payload = response.json()
        cache_file.write_text(
            json.dumps(payload, ensure_ascii=False),
            encoding="utf-8",
        )

    place_rows = read_osm_elements(payload, city)
    imported_count = save_places_and_stays(place_rows, city, db)

    return {
        "city": city,
        "records_received": len(place_rows),
        "osm_accommodations_added": imported_count,
        "cache_file": str(cache_file),
    }
