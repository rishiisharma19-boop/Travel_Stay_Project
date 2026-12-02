"""Main Flask application for the Roamly travel and stay assistant."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from recommendation_engine import TravelRecommendationEngine, norm
from services.osm_service import fetch_city_osm, init_tables


# Project paths and Flask setup.
PROJECT_ROOT = Path(__file__).resolve().parent
DATABASE_PATH = PROJECT_ROOT / "travel_stay.db"

app = Flask(__name__)
app.secret_key = os.environ.get(
    "ROAMLY_SECRET_KEY",
    "roamly-local-development-key-change-before-deployment",
)

app.config["JSON_SORT_KEYS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# The recommendation engine is loaded once when the application starts.
recommendation_engine = None


def get_database_connection():
    """Open a connection to Roamly's SQLite database."""
    return sqlite3.connect(DATABASE_PATH)


def seed_popular_destinations():
    """Add a few popular destinations without deleting existing records."""
    popular_destinations = [
        ("Goa", "Goa", "India"),
        ("Ooty", "Tamil Nadu", "India"),
        ("Manali", "Himachal Pradesh", "India"),
        ("Shimla", "Himachal Pradesh", "India"),
        ("Mussoorie", "Uttarakhand", "India"),
        ("Jaipur", "Rajasthan", "India"),
    ]

    with get_database_connection() as connection:
        for city, state, country in popular_destinations:
            destination_id = "dest_" + hashlib.sha1(
                f"{norm(city)}|{norm(state)}|{norm(country)}".encode()
            ).hexdigest()[:16]

            connection.execute(
                """
                INSERT INTO destinations (
                    destination_id, city, state, country
                )
                SELECT ?, ?, ?, ?
                WHERE NOT EXISTS (
                    SELECT 1
                    FROM destinations
                    WHERE lower(city) = lower(?)
                      AND lower(state) = lower(?)
                      AND lower(country) = lower(?)
                )
                """,
                (
                    destination_id,
                    city,
                    state,
                    country,
                    city,
                    state,
                    country,
                ),
            )

            connection.execute(
                """
                UPDATE destinations
                SET destination_id = ?
                WHERE lower(city) = lower(?)
                  AND lower(state) = lower(?)
                  AND lower(country) = lower(?)
                  AND (destination_id IS NULL OR destination_id = '')
                """,
                (destination_id, city, state, country),
            )

        # Use the actual Ooty ID from the master table. This avoids assigning
        # a guessed ID to existing stay records.
        ooty_row = connection.execute(
            """
            SELECT destination_id
            FROM destinations
            WHERE lower(city) = 'ooty'
              AND lower(state) = 'tamil nadu'
              AND lower(country) = 'india'
              AND destination_id IS NOT NULL
            LIMIT 1
            """
        ).fetchone()

        if ooty_row:
            connection.execute(
                """
                UPDATE stays
                SET destination_id = ?
                WHERE lower(city) = 'ooty'
                  AND (destination_id IS NULL OR destination_id = '')
                """,
                (ooty_row[0],),
            )


def seed_known_places():
    """Add starter landmarks for autocomplete before an OSM import."""
    known_places = [
        ("Manali", "Hidimba Devi Temple", "temple", 32.2433, 77.1892),
        ("Manali", "Manali Mall Road", "town centre", 32.2396, 77.1887),
        ("Manali", "Solang Valley", "viewpoint", 32.3167, 77.1633),
        ("Ujjain", "Mahakaleshwar Temple", "temple", 23.1828, 75.7682),
        ("Ujjain", "Harsiddhi Mata Temple", "temple", 23.1815, 75.7705),
        ("Ujjain", "Ram Ghat", "ghat", 23.1822, 75.7720),
        ("Ooty", "Ooty Lake", "attraction", 11.4064, 76.6932),
        ("Ooty", "Government Botanical Garden", "garden", 11.4170, 76.7110),
        ("Ooty", "Doddabetta Peak", "viewpoint", 11.4002, 76.7350),
        ("Goa", "Baga Beach", "beach", 15.5553, 73.7517),
        ("Goa", "Calangute Beach", "beach", 15.5440, 73.7550),
        ("Goa", "Colva Beach", "beach", 15.2798, 73.9220),
    ]

    with get_database_connection() as connection:
        for city, name, category, latitude, longitude in known_places:
            if city == "Manali":
                state = "Himachal Pradesh"
            elif city == "Ujjain":
                state = "Madhya Pradesh"
            elif city == "Ooty":
                state = "Tamil Nadu"
            else:
                state = "Goa"

            place_id = f"{norm(city)}:{norm(name)}"

            connection.execute(
                """
                INSERT OR IGNORE INTO places (
                    osm_type, osm_id, name, category, city, state, country,
                    latitude, longitude, tags_json, source
                )
                VALUES (
                    'curated', ?, ?, ?, ?, ?, 'India', ?, ?,
                    '{}', 'Roamly curated starter data'
                )
                """,
                (
                    place_id,
                    name,
                    category,
                    city,
                    state,
                    latitude,
                    longitude,
                ),
            )


def refresh_recommendation_engine():
    """Reload the recommendation engine after stay data has changed."""
    global recommendation_engine
    recommendation_engine = TravelRecommendationEngine(DATABASE_PATH)


def make_json_safe(value):
    """Convert nested data and NumPy values into JSON-compatible values."""
    if isinstance(value, dict):
        return {
            str(key): make_json_safe(item)
            for key, item in value.items()
        }

    if isinstance(value, (list, tuple)):
        return [make_json_safe(item) for item in value]

    # NumPy values have an item() method that returns a normal Python value.
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass

    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None

    return value


def initialize_app():
    """Create required tables and starter records when Flask starts."""
    init_tables(DATABASE_PATH)

    with get_database_connection() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """
        )

    seed_popular_destinations()
    seed_known_places()

    if recommendation_engine is None:
        refresh_recommendation_engine()


# ---------------------------------------------------------------------------
# Page routes
# ---------------------------------------------------------------------------

@app.get("/")
def home():
    """Show the planner to signed-in users."""
    if not session.get("user_id"):
        return redirect(url_for("login_page"))

    return render_template(
        "index.html",
        current_user=session.get("user_name"),
        current_email=session.get("user_email"),
    )


@app.get("/results")
def results_page():
    """Show the saved recommendation results page."""
    if not session.get("user_id"):
        return redirect(url_for("login_page"))

    return render_template(
        "results.html",
        current_user=session.get("user_name"),
    )


@app.get("/stay-details")
def stay_details_page():
    """Show details for the recommendation selected by the user."""
    if not session.get("user_id"):
        return redirect(url_for("login_page"))

    return render_template(
        "stay_details.html",
        current_user=session.get("user_name"),
    )


@app.get("/signup")
def signup_page():
    """Open the account creation page."""
    if session.get("user_id"):
        return redirect(url_for("home"))

    return render_template("signup.html", mode="signup")


@app.get("/login")
def login_page():
    """Open the login page."""
    if session.get("user_id"):
        return redirect(url_for("home"))

    return render_template("signup.html", mode="login")


# ---------------------------------------------------------------------------
# Account routes
# ---------------------------------------------------------------------------

@app.post("/api/signup")
def signup_api():
    """Create a new user account and start the user's session."""
    data = request.get_json(silent=True) or {}

    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if len(name) < 2 or len(name) > 80:
        return jsonify({
            "message": "Enter a name between 2 and 80 characters."
        }), 400

    email_pattern = r"[^@\s]+@[^@\s]+\.[^@\s]+"
    if not re.fullmatch(email_pattern, email):
        return jsonify({"message": "Enter a valid email address."}), 400

    if len(password) < 8:
        return jsonify({
            "message": "Use a password with at least 8 characters."
        }), 400

    try:
        with get_database_connection() as connection:
            cursor = connection.execute(
                """
                INSERT INTO users (full_name, email, password_hash)
                VALUES (?, ?, ?)
                """,
                (name, email, generate_password_hash(password)),
            )
            user_id = cursor.lastrowid

    except sqlite3.IntegrityError:
        return jsonify({
            "message": "An account with this email already exists. Please log in."
        }), 409

    session.clear()
    session.update({
        "user_id": user_id,
        "user_name": name,
        "user_email": email,
    })

    return jsonify({
        "status": "success",
        "redirect": "/",
    })


@app.post("/api/login")
def login_api():
    """Check login details and create a session for a valid user."""
    data = request.get_json(silent=True) or {}

    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    with get_database_connection() as connection:
        user = connection.execute(
            """
            SELECT user_id, full_name, email, password_hash
            FROM users
            WHERE email = ?
            """,
            (email,),
        ).fetchone()

    if not user or not check_password_hash(user[3], password):
        return jsonify({
            "message": "Email or password is incorrect."
        }), 401

    session.clear()
    session.update({
        "user_id": user[0],
        "user_name": user[1],
        "user_email": user[2],
    })

    return jsonify({
        "status": "success",
        "redirect": "/",
    })


@app.post("/logout")
def logout():
    """End the current user's session."""
    session.clear()
    return redirect(url_for("login_page"))


# ---------------------------------------------------------------------------
# Data and planner API routes
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    """Return basic row counts so the frontend can check the database."""
    with get_database_connection() as connection:
        stay_count = connection.execute(
            "SELECT COUNT(*) FROM stays"
        ).fetchone()[0]

        destination_count = connection.execute(
            "SELECT COUNT(*) FROM destinations"
        ).fetchone()[0]

        place_count = connection.execute(
            "SELECT COUNT(*) FROM places"
        ).fetchone()[0]

    return jsonify({
        "status": "ok",
        "stays": stay_count,
        "destinations": destination_count,
        "places": place_count,
    })


@app.get("/api/destinations")
def destinations():
    """Return matching cities for the destination autocomplete."""
    search_text = request.args.get("q", "").strip()

    if len(search_text) < 2:
        return jsonify([])

    search_pattern = f"%{search_text}%"

    with get_database_connection() as connection:
        master_destinations = connection.execute(
            """
            SELECT destination_id, city, state, country
            FROM destinations
            WHERE city LIKE ?
            ORDER BY city
            LIMIT 30
            """,
            (search_pattern,),
        ).fetchall()

        stay_cities = connection.execute(
            """
            SELECT NULL, city, state, country
            FROM stays
            WHERE city LIKE ?
            GROUP BY city, state, country
            ORDER BY city
            LIMIT 30
            """,
            (search_pattern,),
        ).fetchall()

    results = []
    seen_destinations = set()

    for row in list(master_destinations) + list(stay_cities):
        city_key = norm(row[1])
        state_key = norm(row[2])
        country_key = norm(row[3])
        unique_key = (city_key, state_key, country_key)

        if unique_key in seen_destinations:
            continue

        seen_destinations.add(unique_key)

        results.append({
            "destination_id": row[0],
            "city": row[1],
            "state": row[2],
            "country": row[3],
        })

    return jsonify(results[:20])


@app.get("/api/questions")
def questions():
    """Return follow-up questions based on the selected recommendation mode."""
    city = request.args.get("city", "").strip()
    mode = request.args.get("mode", "destination_to_stay")
    purpose = request.args.get("purpose", "").strip()
    city_key = norm(city)

    if mode == "stay_to_destination":
        return jsonify({
            "questions": [
                {
                    "id": "purpose",
                    "label": "What kind of trip are you planning?",
                    "type": "select",
                    "options": [
                        "Nature and mountains",
                        "Beach holiday",
                        "Temple and heritage",
                        "Family vacation",
                        "Adventure and outdoors",
                        "Relaxation",
                        "Food and culture",
                        "Workation",
                    ],
                },
                {
                    "id": "landscape",
                    "label": "What kind of place would you enjoy?",
                    "type": "select",
                    "options": [
                        "Mountains and hill stations",
                        "Beaches and coastline",
                        "Forests, lakes and greenery",
                        "Historic cities and temples",
                        "A mix of everything",
                    ],
                },
                {
                    "id": "climate",
                    "label": "What weather do you prefer?",
                    "type": "select",
                    "options": [
                        "Cool weather",
                        "Pleasant weather",
                        "Warm and sunny",
                        "No preference",
                    ],
                },
                {
                    "id": "region",
                    "label": "Which part of India would you prefer?",
                    "type": "select",
                    "options": [
                        "North India",
                        "South India",
                        "West India",
                        "East and Northeast India",
                        "Anywhere in India",
                    ],
                },
                {
                    "id": "companions",
                    "label": "Who is travelling?",
                    "type": "select",
                    "options": [
                        "Solo",
                        "Couple",
                        "Family with children",
                        "Friends",
                        "Group",
                    ],
                },
            ],
            "context": (
                "These answers help Roamly rank destinations by the kind of "
                "experience you want. Suggestions depend on available stay "
                "and destination data."
            ),
        })

    if mode == "complete_trip":
        return jsonify({
            "questions": [
                {
                    "id": "purpose",
                    "label": "What is the main purpose of your trip?",
                    "type": "select",
                    "options": [
                        "Relaxation",
                        "Adventure and outdoors",
                        "Sightseeing and culture",
                        "Temple and heritage",
                        "Beach holiday",
                        "Family vacation",
                        "Food and local experiences",
                        "Romantic getaway",
                    ],
                },
                {
                    "id": "companions",
                    "label": "Who will be travelling?",
                    "type": "select",
                    "options": [
                        "Solo",
                        "Couple",
                        "Family with children",
                        "Friends",
                        "Group",
                    ],
                },
                {
                    "id": "duration",
                    "label": "How long is the trip?",
                    "type": "select",
                    "options": [
                        "Weekend (1-2 nights)",
                        "3-4 days",
                        "5-7 days",
                        "8-10 days",
                        "More than 10 days",
                    ],
                },
                {
                    "id": "travel_month",
                    "label": "When are you planning to travel?",
                    "type": "select",
                    "options": [
                        "January-March",
                        "April-June",
                        "July-September",
                        "October-December",
                        "Dates are flexible",
                    ],
                },
                {
                    "id": "landscape",
                    "label": "What kind of destination attracts you?",
                    "type": "select",
                    "options": [
                        "Mountains and hill stations",
                        "Beaches and coastline",
                        "Forests, lakes and greenery",
                        "Historic cities and temples",
                        "A mix of everything",
                    ],
                },
                {
                    "id": "region",
                    "label": "Which region should we focus on?",
                    "type": "select",
                    "options": [
                        "North India",
                        "South India",
                        "West India",
                        "East and Northeast India",
                        "Anywhere in India",
                    ],
                },
                {
                    "id": "pace",
                    "label": "What pace do you prefer?",
                    "type": "select",
                    "options": [
                        "Slow and relaxed",
                        "Balanced",
                        "Packed with activities",
                    ],
                },
            ],
            "context": (
                "Roamly uses these answers to rank destination ideas and "
                "suggest stays. Travel dates and budgets are not live "
                "availability or price checks."
            ),
        })

    if city_key == "ujjain":
        questions_list = [
            {
                "id": "purpose",
                "label": "What brings you to Ujjain?",
                "type": "select",
                "options": [
                    "Mahakaleshwar darshan",
                    "Other temple visits",
                    "Heritage and sightseeing",
                    "Family trip",
                    "Business",
                    "Relaxation",
                ],
                "default": "Mahakaleshwar darshan",
            }
        ]

        if norm(purpose) in {"", "mahakaleshwar darshan", "other temple visits"}:
            attraction_options = [
                "Mahakaleshwar Temple",
                "Harsiddhi Mata Temple",
                "Kal Bhairav Temple",
                "Ram Ghat",
            ]

            default_attraction = (
                "Mahakaleshwar Temple"
                if norm(purpose) != "other temple visits"
                else None
            )

            questions_list.append({
                "id": "attraction",
                "label": "Which temple or sacred place should be nearby?",
                "type": "select",
                "options": attraction_options,
                "default": default_attraction,
            })

            questions_list.append({
                "id": "radius_km",
                "label": "Maximum distance from that place",
                "type": "select",
                "options": [
                    {"label": "Within 500 metres", "value": 0.5},
                    {"label": "Within 1 km", "value": 1},
                    {"label": "Within 3 km", "value": 3},
                    {"label": "Flexible, nearest first", "value": 10},
                ],
                "default": 1,
            })
        else:
            questions_list.append({
                "id": "attraction",
                "label": "Which area or landmark matters?",
                "type": "select",
                "options": [
                    "Ram Ghat",
                    "Ujjain city centre",
                    "No specific landmark",
                ],
            })

        questions_list.extend([
            {
                "id": "companions",
                "label": "Who is travelling?",
                "type": "select",
                "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
            },
            {
                "id": "priority",
                "label": "What matters most in your stay?",
                "type": "select",
                "options": [
                    "Closest possible location",
                    "Comfort and cleanliness",
                    "Family-friendly facilities",
                    "Quiet and peaceful area",
                    "Best-rated property",
                ],
            },
        ])

        return jsonify({
            "questions": questions_list,
            "context": (
                "Ujjain is treated as a temple-focused destination. "
                "Mountain-view and beach preferences are hidden because "
                "they are not relevant to this city."
            ),
        })

    if city_key == "goa":
        questions_list = [
            {
                "id": "purpose",
                "label": "What kind of Goa trip are you planning?",
                "type": "select",
                "options": [
                    "Beach holiday",
                    "Nightlife and cafes",
                    "Family vacation",
                    "Relaxation",
                    "Sightseeing",
                    "Workation",
                ],
                "default": "Beach holiday",
            },
            {
                "id": "attraction",
                "label": "Which part of Goa would you prefer?",
                "type": "select",
                "options": [
                    "North Goa beaches",
                    "South Goa beaches",
                    "Panaji and Old Goa",
                    "No specific area",
                ],
            },
            {
                "id": "radius_km",
                "label": "How close should your stay be to the beach or area?",
                "type": "select",
                "options": [
                    {"label": "Within 1 km", "value": 1},
                    {"label": "Within 3 km", "value": 3},
                    {"label": "Within 5 km", "value": 5},
                    {"label": "Flexible", "value": 20},
                ],
                "default": 5,
            },
            {
                "id": "companions",
                "label": "Who is travelling?",
                "type": "select",
                "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
            },
            {
                "id": "priority",
                "label": "What matters most?",
                "type": "select",
                "options": [
                    "Beach access",
                    "Nightlife and cafes",
                    "Peaceful surroundings",
                    "Family-friendly facilities",
                    "Comfort and cleanliness",
                ],
            },
        ]

        return jsonify({
            "questions": questions_list,
            "context": (
                "Goa recommendations prioritise beach and coastal areas. "
                "Goa is a large state, so imported map coverage depends "
                "on the selected search area."
            ),
        })

    if city_key == "ooty":
        questions_list = [
            {
                "id": "purpose",
                "label": "What would you like to experience in Ooty?",
                "type": "select",
                "options": [
                    "Nature and mountain views",
                    "Tea gardens",
                    "Family sightseeing",
                    "Relaxing resort stay",
                    "Adventure and outdoors",
                ],
                "default": "Nature and mountain views",
            },
            {
                "id": "attraction",
                "label": "Which nearby place or area interests you?",
                "type": "select",
                "options": [
                    "Ooty Lake",
                    "Botanical Garden",
                    "Doddabetta Peak",
                    "Tea gardens",
                    "No specific attraction",
                ],
            },
            {
                "id": "radius_km",
                "label": "Preferred distance from this place",
                "type": "select",
                "options": [
                    {"label": "Within 1 km", "value": 1},
                    {"label": "Within 3 km", "value": 3},
                    {"label": "Within 5 km", "value": 5},
                    {"label": "Flexible", "value": 10},
                ],
                "default": 3,
            },
            {
                "id": "companions",
                "label": "Who is travelling?",
                "type": "select",
                "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
            },
            {
                "id": "priority",
                "label": "What matters most in your stay?",
                "type": "select",
                "options": [
                    "Mountain views",
                    "Quiet surroundings",
                    "Easy access to sightseeing",
                    "Family-friendly facilities",
                    "Comfort and cleanliness",
                ],
            },
        ]

        return jsonify({
            "questions": questions_list,
            "context": (
                "Ooty is treated as a hill-station and nature destination, "
                "so nature, viewpoints and tea-garden preferences are prioritised."
            ),
        })

    questions_list = [
        {
            "id": "purpose",
            "label": "What is the main purpose of this trip?",
            "type": "select",
            "options": [
                "Sightseeing",
                "Nature and outdoors",
                "Family trip",
                "Business",
                "Relaxation",
                "Religious visit",
            ],
        }
    ]

    purpose_key = norm(purpose)

    if purpose_key in {"religious visit", "temple darshan"}:
        attraction_label = "Which temple or pilgrimage site should be nearby?"
    elif purpose_key in {"nature and outdoors", "nature outdoors"}:
        attraction_label = "Which nature area, lake or viewpoint should be nearby?"
    elif purpose_key == "business":
        attraction_label = "Which business district, venue or station should be nearby?"
    else:
        attraction_label = "Any attraction or area you want to stay near?"

    questions_list.extend([
        {
            "id": "attraction",
            "label": attraction_label,
            "type": "text",
            "placeholder": "Start typing a temple, beach, viewpoint or area",
        },
        {
            "id": "radius_km",
            "label": "Preferred distance (km)",
            "type": "select",
            "options": [
                {"label": "Within 1 km", "value": 1},
                {"label": "Within 3 km", "value": 3},
                {"label": "Within 5 km", "value": 5},
                {"label": "Flexible", "value": 10},
            ],
            "default": 3,
        },
        {
            "id": "companions",
            "label": "Who is travelling?",
            "type": "select",
            "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
        },
        {
            "id": "priority",
            "label": "What matters most in your stay?",
            "type": "select",
            "options": [
                "Closest possible location",
                "Comfort and cleanliness",
                "Family-friendly facilities",
                "Quiet and peaceful area",
                "Best-rated property",
            ],
        },
    ])

    return jsonify({
        "questions": questions_list,
        "context": (
            "Questions adapt to your destination and trip purpose. "
            "Distances are straight-line estimates."
        ),
    })


@app.get("/api/places/search")
def search_places():
    """Search landmarks within the city selected by the user."""
    city = request.args.get("city", "").strip()
    search_text = request.args.get("q", "").strip()

    if not city or len(search_text) < 2:
        return jsonify([])

    query_words = [
        word for word in norm(search_text).split()
        if word
    ]

    with get_database_connection() as connection:
        matching_places = connection.execute(
            """
            SELECT place_id, name, category, city, latitude, longitude
            FROM places
            WHERE lower(city) = lower(?)
              AND lower(name) LIKE ?
            ORDER BY
                CASE WHEN lower(name) = lower(?) THEN 0 ELSE 1 END,
                length(name),
                name
            LIMIT 40
            """,
            (city, f"%{search_text}%", search_text),
        ).fetchall()

    if query_words and not matching_places:
        # This fallback is still limited to the selected city.
        with get_database_connection() as connection:
            matching_places = connection.execute(
                """
                SELECT place_id, name, category, city, latitude, longitude
                FROM places
                WHERE lower(city) = lower(?)
                ORDER BY name
                LIMIT 300
                """,
                (city,),
            ).fetchall()

        matching_places = [
            row
            for row in matching_places
            if all(word in norm(row[1]).split() for word in query_words)
        ]

    return jsonify([
        {
            "place_id": row[0],
            "name": row[1],
            "category": row[2],
            "latitude": row[4],
            "longitude": row[5],
        }
        for row in matching_places[:12]
    ])


@app.post("/api/recommend")
def recommend():
    """Validate planner answers and run the selected recommendation mode."""
    if not session.get("user_id"):
        return jsonify({
            "status": "error",
            "message": "Please log in first.",
        }), 401

    data = request.get_json(silent=True) or {}

    mode = data.get("mode", "destination_to_stay")
    city = (data.get("city") or "").strip()
    property_type = data.get("property_type") or None
    preferences = data.get("preferences") or []
    purpose = data.get("purpose") or None
    attraction = data.get("attraction") or None

    context_fields = (
        "landscape",
        "climate",
        "region",
        "companions",
        "duration",
        "travel_month",
        "pace",
        "priority",
    )

    travel_context = {
        key: data.get(key)
        for key in context_fields
        if data.get(key)
    }

    try:
        radius_km = float(data.get("radius_km") or 1)

        if (
            not math.isfinite(radius_km)
            or radius_km < 0.5
            or radius_km > 100
        ):
            raise ValueError

    except (TypeError, ValueError):
        return jsonify({
            "status": "error",
            "message": "Distance must be between 0.5 and 100 km.",
        }), 400

    if not isinstance(preferences, list):
        return jsonify({
            "status": "error",
            "message": "Preferences must be a list.",
        }), 400

    if mode == "destination_to_stay":
        if not city:
            return jsonify({
                "status": "error",
                "message": "Choose a destination.",
            }), 400

        results = recommendation_engine.recommend_stays(
            city,
            property_type,
            preferences,
            purpose,
            attraction,
            radius_km,
            10,
            travel_context,
        )

        target_place = recommendation_engine._target_place(
            city,
            purpose,
            attraction,
        )

        response_data = {
            "status": "success",
            "mode": mode,
            "count": len(results),
            "results": results,
            "target_place": target_place,
            "radius_km": radius_km if target_place else None,
            "message": (
                "Distances are straight-line estimates, not walking or driving routes."
                if target_place
                else None
            ),
        }

        return jsonify(make_json_safe(response_data))

    if mode == "stay_to_destination":
        results = recommendation_engine.recommend_destinations(
            property_type,
            preferences,
            purpose,
            10,
            travel_context,
        )

    elif mode == "complete_trip":
        results = recommendation_engine.recommend_complete_trip(
            property_type,
            preferences,
            purpose,
            5,
            travel_context,
        )

    else:
        return jsonify({
            "status": "error",
            "message": "Unknown recommendation mode.",
        }), 400

    return jsonify(make_json_safe({
        "status": "success",
        "mode": mode,
        "count": len(results),
        "results": results,
    }))


@app.post("/api/osm/import-city")
def osm_import_city():
    """Import nearby map data after a signed-in user requests it."""
    if not session.get("user_id"):
        return jsonify({
            "status": "error",
            "message": "Please log in first.",
        }), 401

    data = request.get_json(silent=True) or {}
    city = (data.get("city") or "").strip()

    if not city:
        return jsonify({
            "status": "error",
            "message": "City is required.",
        }), 400

    try:
        result = fetch_city_osm(
            city,
            radius_m=int(data.get("radius_m", 8000)),
            refresh=bool(data.get("refresh", False)),
            db=DATABASE_PATH,
        )

        refresh_recommendation_engine()

        return jsonify({
            "status": "success",
            **result,
        })

    except Exception as error:
        return jsonify({
            "status": "error",
            "message": str(error),
        }), 502


@app.get("/api/places")
def places():
    """Return saved landmarks for the selected city or area."""
    city = request.args.get("city", "").strip()

    with get_database_connection() as connection:
        place_rows = connection.execute(
            """
            SELECT place_id, name, category, latitude, longitude
            FROM places
            WHERE city LIKE ?
            ORDER BY category, name
            LIMIT 300
            """,
            (f"%{city}%",),
        ).fetchall()

    return jsonify([
        {
            "place_id": row[0],
            "name": row[1],
            "category": row[2],
            "latitude": row[3],
            "longitude": row[4],
        }
        for row in place_rows
    ])


# Set up the database tables and load the recommendation engine.
initialize_app()


if __name__ == "__main__":
    app.run(
        host="127.0.0.1",
        port=5000,
        debug=False,
    )
