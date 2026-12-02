"""Flask routes and helper functions for the Roamly travel planner."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
from pathlib import Path

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from recommendation_engine import TravelRecommendationEngine, norm, haversine_km
from werkzeug.security import check_password_hash, generate_password_hash
from services.osm_service import fetch_city_osm, init_tables

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "travel_stay.db"
app = Flask(__name__)
app.secret_key = os.environ.get(
    "ROAMLY_SECRET_KEY", "roamly-local-development-key-change-before-deployment"
)
app.config["JSON_SORT_KEYS"] = False
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

# The engine is loaded once during startup and refreshed after OSM imports.
engine = None


def db():
    """Open a connection to the Roamly SQLite database."""
    return sqlite3.connect(DB_PATH)


def seed_popular_destinations():
    """Add searchable destination entries without deleting the user's existing data."""
    seeds = [
        ("Goa", "Goa", "India"),
        ("Ooty", "Tamil Nadu", "India"),
        ("Manali", "Himachal Pradesh", "India"),
        ("Shimla", "Himachal Pradesh", "India"),
        ("Mussoorie", "Uttarakhand", "India"),
        ("Jaipur", "Rajasthan", "India"),
    ]
    with db() as con:
        for city, state, country in seeds:
            did = (
                "dest_"
                + hashlib.sha1(f"{norm(city)}|{norm(state)}|{norm(country)}".encode()).hexdigest()[
                    :16
                ]
            )
            con.execute(
                """INSERT INTO destinations(destination_id,city,state,country)
                SELECT ?,?,?,? WHERE NOT EXISTS
                (SELECT 1 FROM destinations WHERE lower(city)=lower(?) AND lower(state)=lower(?) AND lower(country)=lower(?))""",
                (did, city, state, country, city, state, country),
            )
            con.execute(
                """UPDATE destinations SET destination_id=?
                WHERE lower(city)=lower(?) AND lower(state)=lower(?) AND lower(country)=lower(?)
                  AND (destination_id IS NULL OR destination_id='')""",
                (did, city, state, country),
            )
        # Use the actual canonical ID already in the master table, not a guessed ID.
        ooty = con.execute(
            """SELECT destination_id FROM destinations
            WHERE lower(city)='ooty' AND lower(state)='tamil nadu' AND lower(country)='india'
            AND destination_id IS NOT NULL LIMIT 1"""
        ).fetchone()
        if ooty:
            con.execute(
                "UPDATE stays SET destination_id=? WHERE lower(city)='ooty' AND (destination_id IS NULL OR destination_id='')",
                (ooty[0],),
            )


def seed_known_places():
    # Curated starter landmarks make attraction autocomplete useful before a user runs an OSM refresh.
    known = [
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
    with db() as con:
        for city, name, category, lat, lon in known:
            con.execute(
                """INSERT OR IGNORE INTO places(osm_type,osm_id,name,category,city,state,country,latitude,longitude,tags_json,source)
                VALUES('curated',?,?,?,?,?,'India',?,?, '{}','Roamly curated starter data')""",
                (
                    f"{norm(city)}:{norm(name)}",
                    name,
                    category,
                    city,
                    (
                        "Himachal Pradesh"
                        if city == "Manali"
                        else (
                            "Madhya Pradesh"
                            if city == "Ujjain"
                            else "Tamil Nadu" if city == "Ooty" else "Goa"
                        )
                    ),
                    lat,
                    lon,
                ),
            )


def refresh_engine():
    global engine
    engine = TravelRecommendationEngine(DB_PATH)


def clean(value):
    """Convert NumPy values and missing numbers into JSON-safe values."""
    if isinstance(value, dict):
        return {str(k): clean(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [clean(v) for v in value]
    if hasattr(value, "item"):
        try:
            value = value.item()
        except Exception:
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    return value


def initialize_app():
    """Run one-time schema/seeding work at startup, never on every HTTP request."""
    global engine
    init_tables(DB_PATH)
    with db() as con:
        con.execute(
            "CREATE TABLE IF NOT EXISTS users (user_id INTEGER PRIMARY KEY AUTOINCREMENT, full_name TEXT NOT NULL, email TEXT NOT NULL UNIQUE COLLATE NOCASE, password_hash TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"
        )
    seed_popular_destinations()
    seed_known_places()
    if engine is None:
        refresh_engine()


@app.get("/")
def home():
    if not session.get("user_id"):
        return redirect(url_for("login_page"))
    return render_template(
        "index.html", current_user=session.get("user_name"), current_email=session.get("user_email")
    )


@app.get("/results")
def results_page():
    if not session.get("user_id"):
        return redirect(url_for("login_page"))
    return render_template("results.html", current_user=session.get("user_name"))


@app.get("/stay-details")
def stay_details_page():
    if not session.get("user_id"):
        return redirect(url_for("login_page"))
    return render_template("stay_details.html", current_user=session.get("user_name"))


@app.get("/signup")
def signup_page():
    if session.get("user_id"):
        return redirect(url_for("home"))
    return render_template("signup.html", mode="signup")


@app.get("/login")
def login_page():
    if session.get("user_id"):
        return redirect(url_for("home"))
    return render_template("signup.html", mode="login")


@app.post("/api/signup")
def signup_api():
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    if len(name) < 2 or len(name) > 80:
        return jsonify({"message": "Enter a name between 2 and 80 characters."}), 400
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify({"message": "Enter a valid email address."}), 400
    if len(password) < 8:
        return jsonify({"message": "Use a password with at least 8 characters."}), 400
    try:
        with db() as con:
            cur = con.execute(
                "INSERT INTO users(full_name,email,password_hash) VALUES(?,?,?)",
                (name, email, generate_password_hash(password)),
            )
            uid = cur.lastrowid
    except sqlite3.IntegrityError:
        return (
            jsonify({"message": "An account with this email already exists. Please log in."}),
            409,
        )
    session.clear()
    session.update({"user_id": uid, "user_name": name, "user_email": email})
    return jsonify({"status": "success", "redirect": "/"})


@app.post("/api/login")
def login_api():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    with db() as con:
        row = con.execute(
            "SELECT user_id,full_name,email,password_hash FROM users WHERE email=?", (email,)
        ).fetchone()
    if not row or not check_password_hash(row[3], password):
        return jsonify({"message": "Email or password is incorrect."}), 401
    session.clear()
    session.update({"user_id": row[0], "user_name": row[1], "user_email": row[2]})
    return jsonify({"status": "success", "redirect": "/"})


@app.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("login_page"))


@app.get("/api/health")
def health():
    with db() as c:
        stays = c.execute("SELECT COUNT(*) FROM stays").fetchone()[0]
        destinations = c.execute("SELECT COUNT(*) FROM destinations").fetchone()[0]
        places = c.execute("SELECT COUNT(*) FROM places").fetchone()[0]
    return jsonify({"status": "ok", "stays": stays, "destinations": destinations, "places": places})


@app.get("/api/destinations")
def destinations():
    q = request.args.get("q", "").strip()
    if len(q) < 2:
        return jsonify([])
    pattern = f"%{q}%"
    with db() as c:
        master = c.execute(
            """SELECT destination_id,city,state,country FROM destinations
            WHERE city LIKE ? ORDER BY city LIMIT 30""",
            (pattern,),
        ).fetchall()
        stay_cities = c.execute(
            """SELECT NULL, city, state, country FROM stays
            WHERE city LIKE ? GROUP BY city,state,country ORDER BY city LIMIT 30""",
            (pattern,),
        ).fetchall()
    found, seen = [], set()
    for r in list(master) + list(stay_cities):
        key = (norm(r[1]), norm(r[2]), norm(r[3]))
        if key in seen:
            continue
        seen.add(key)
        found.append({"destination_id": r[0], "city": r[1], "state": r[2], "country": r[3]})
    return jsonify(found[:20])


@app.get("/api/questions")
def questions():
    city = request.args.get("city", "").strip()
    mode = request.args.get("mode", "destination_to_stay")
    purpose = request.args.get("purpose", "").strip()
    c = norm(city)
    if mode == "stay_to_destination":
        return jsonify(
            {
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
                        "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
                    },
                ],
                "context": "These answers help Roamly rank destinations by the kind of experience you want. Suggestions depend on available stay and destination data.",
            }
        )
    if mode == "complete_trip":
        return jsonify(
            {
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
                        "options": ["Solo", "Couple", "Family with children", "Friends", "Group"],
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
                        "options": ["Slow and relaxed", "Balanced", "Packed with activities"],
                    },
                ],
                "context": "Roamly uses these answers to rank destination ideas and suggest stays. Travel dates and budgets are not live-availability or price checks.",
            }
        )
    if c == "ujjain":
        qs = [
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
            opts = [
                "Mahakaleshwar Temple",
                "Harsiddhi Mata Temple",
                "Kal Bhairav Temple",
                "Ram Ghat",
            ]
            default = "Mahakaleshwar Temple" if norm(purpose) != "other temple visits" else None
            qs.append(
                {
                    "id": "attraction",
                    "label": "Which temple or sacred place should be nearby?",
                    "type": "select",
                    "options": opts,
                    "default": default,
                }
            )
            qs.append(
                {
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
                }
            )
        else:
            qs.append(
                {
                    "id": "attraction",
                    "label": "Which area or landmark matters?",
                    "type": "select",
                    "options": ["Ram Ghat", "Ujjain city centre", "No specific landmark"],
                }
            )
        qs.extend(
            [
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
            ]
        )
        return jsonify(
            {
                "questions": qs,
                "context": "Ujjain is treated as a temple-focused destination. Mountain-view and beach preferences are hidden because they are not relevant to this city.",
            }
        )
    if c == "goa":
        qs = [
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
            }
        ]
        qs.append(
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
            }
        )
        qs.append(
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
            }
        )
        qs.extend(
            [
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
        )
        return jsonify(
            {
                "questions": qs,
                "context": "Goa recommendations prioritise beach and coastal areas. Goa is a large state, so imported map coverage depends on the selected search area.",
            }
        )
    if c == "ooty":
        qs = [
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
            }
        ]
        qs.append(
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
            }
        )
        qs.append(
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
            }
        )
        qs.extend(
            [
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
        )
        return jsonify(
            {
                "questions": qs,
                "context": "Ooty is treated as a hill-station and nature destination, so nature, viewpoints and tea-garden preferences are prioritised.",
            }
        )
    qs = [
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
    if norm(purpose) in {"religious visit", "temple darshan"}:
        label = "Which temple or pilgrimage site should be nearby?"
    elif norm(purpose) in {"nature and outdoors", "nature outdoors"}:
        label = "Which nature area, lake or viewpoint should be nearby?"
    elif norm(purpose) == "business":
        label = "Which business district, venue or station should be nearby?"
    else:
        label = "Any attraction or area you want to stay near?"
    qs.extend(
        [
            {
                "id": "attraction",
                "label": label,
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
        ]
    )
    return jsonify(
        {
            "questions": qs,
            "context": "Questions adapt to your destination and trip purpose. Distances are straight-line estimates.",
        }
    )


@app.get("/api/places/search")
def search_places():
    city = request.args.get("city", "").strip()
    q = request.args.get("q", "").strip()
    if not city or len(q) < 2:
        return jsonify([])
    city_key, query_key = norm(city), norm(q)
    words = [w for w in query_key.split() if w]
    with db() as c:
        rows = c.execute(
            """SELECT place_id,name,category,city,latitude,longitude
            FROM places WHERE lower(city)=lower(?) AND lower(name) LIKE ?
            ORDER BY CASE WHEN lower(name)=lower(?) THEN 0 ELSE 1 END, length(name), name
            LIMIT 40""",
            (city, f"%{q}%", q),
        ).fetchall()
    if words and not rows:
        # Token fallback remains bounded to the selected city.
        with db() as c:
            rows = c.execute(
                """SELECT place_id,name,category,city,latitude,longitude
                FROM places WHERE lower(city)=lower(?) ORDER BY name LIMIT 300""",
                (city,),
            ).fetchall()
        rows = [r for r in rows if all(w in norm(r[1]).split() for w in words)]
    return jsonify(
        [
            {"place_id": r[0], "name": r[1], "category": r[2], "latitude": r[4], "longitude": r[5]}
            for r in rows[:12]
        ]
    )


@app.post("/api/recommend")
def recommend():
    if not session.get("user_id"):
        return jsonify({"status": "error", "message": "Please log in first."}), 401
    data = request.get_json(silent=True) or {}
    mode = data.get("mode", "destination_to_stay")
    city = (data.get("city") or "").strip()
    property_type = data.get("property_type") or None
    preferences = data.get("preferences") or []
    purpose = data.get("purpose") or None
    attraction = data.get("attraction") or None
    travel_context = {
        k: data.get(k)
        for k in (
            "landscape",
            "climate",
            "region",
            "companions",
            "duration",
            "travel_month",
            "pace",
            "priority",
        )
        if data.get(k)
    }
    try:
        radius = float(data.get("radius_km") or 1)
        if not math.isfinite(radius) or radius < 0.5 or radius > 100:
            raise ValueError
    except (TypeError, ValueError):
        return (
            jsonify({"status": "error", "message": "Distance must be between 0.5 and 100 km."}),
            400,
        )
    if not isinstance(preferences, list):
        return jsonify({"status": "error", "message": "Preferences must be a list."}), 400
    if mode == "destination_to_stay":
        if not city:
            return jsonify({"status": "error", "message": "Choose a destination."}), 400
        results = engine.recommend_stays(
            city, property_type, preferences, purpose, attraction, radius, 10, travel_context
        )
        target = engine._target_place(city, purpose, attraction)
        return jsonify(
            clean(
                {
                    "status": "success",
                    "mode": mode,
                    "count": len(results),
                    "results": results,
                    "target_place": target,
                    "radius_km": radius if target else None,
                    "message": (
                        "Distances are straight-line estimates, not walking or driving routes."
                        if target
                        else None
                    ),
                }
            )
        )
    if mode == "stay_to_destination":
        results = engine.recommend_destinations(
            property_type, preferences, purpose, 10, travel_context
        )
    elif mode == "complete_trip":
        results = engine.recommend_complete_trip(
            property_type, preferences, purpose, 5, travel_context
        )
    else:
        return jsonify({"status": "error", "message": "Unknown recommendation mode."}), 400
    return jsonify(
        clean({"status": "success", "mode": mode, "count": len(results), "results": results})
    )


@app.post("/api/osm/import-city")
def osm_import_city():
    if not session.get("user_id"):
        return jsonify({"status": "error", "message": "Please log in first."}), 401
    data = request.get_json(silent=True) or {}
    city = (data.get("city") or "").strip()
    if not city:
        return jsonify({"status": "error", "message": "City is required."}), 400
    try:
        result = fetch_city_osm(
            city,
            radius_m=int(data.get("radius_m", 8000)),
            refresh=bool(data.get("refresh", False)),
            db=DB_PATH,
        )
        refresh_engine()
        return jsonify({"status": "success", **result})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 502


@app.get("/api/places")
def places():
    city = request.args.get("city", "").strip()
    with db() as c:
        rows = c.execute(
            "SELECT place_id,name,category,latitude,longitude FROM places WHERE city LIKE ? ORDER BY category,name LIMIT 300",
            (f"%{city}%",),
        ).fetchall()
    return jsonify(
        [
            {"place_id": r[0], "name": r[1], "category": r[2], "latitude": r[3], "longitude": r[4]}
            for r in rows
        ]
    )


initialize_app()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
