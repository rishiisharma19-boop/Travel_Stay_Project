"""Recommendation engine for ranking stays and destinations in Roamly.

The score uses a weighted average of the information available for each stay.
Missing fields are left out of the calculation instead of being treated as zero.
"""

from __future__ import annotations

import math
import os
import re
import sqlite3
import unicodedata
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "travel_stay.db"
AMENITY_COLUMNS = {
    "wifi": "has_wifi",
    "wi fi": "has_wifi",
    "wi-fi": "has_wifi",
    "parking": "has_parking",
    "restaurant": "has_restaurant",
    "pool": "has_pool",
    "swimming pool": "has_pool",
    "air conditioning": "has_air_conditioning",
    "ac": "has_air_conditioning",
}
# Weights sum to 100. A factor is only counted when the request asks for it and
# the individual property has enough data to evaluate it.
WEIGHTS = {
    "location": 30,
    "preference": 25,
    "property_type": 15,
    "rating": 15,
    "amenities": 10,
    "review_confidence": 5,
}


def norm(value):
    """Make text easier to compare by removing accents and punctuation."""
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()


def haversine_km(lat1, lon1, lat2, lon2):
    """Return the straight-line distance between two coordinates in km."""
    if any(pd.isna(x) for x in (lat1, lon1, lat2, lon2)):
        return None
    r = 6371.0088
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp, dl = math.radians(float(lat2) - float(lat1)), math.radians(float(lon2) - float(lon1))
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


class TravelRecommendationEngine:
    """Load stay data and rank possible matches for a traveller."""

    def __init__(self, db_path=DB_PATH):
        self.db_path = Path(db_path)
        self.semantic_model = None
        self.semantic_error = None
        self.semantic_enabled = os.getenv("ROAMLY_ENABLE_SEMANTIC", "0").strip() == "1"
        self.reload()

    def reload(self):
        """Read the database and prepare the text model used for matching."""
        self.semantic_model = None
        self.semantic_error = None
        self._semantic_embeddings = None
        with sqlite3.connect(self.db_path) as con:
            self.stays = pd.read_sql_query("SELECT * FROM stays", con)
            self.destinations = pd.read_sql_query("SELECT * FROM destinations", con)
            try:
                self.places = pd.read_sql_query("SELECT * FROM places", con)
            except Exception:
                self.places = pd.DataFrame()
        if self.stays.empty:
            self.vectorizer, self.matrix = None, None
            return
        text_cols = [
            c
            for c in [
                "property_name",
                "property_type",
                "hotel_brand",
                "hotel_description",
                "hotel_facilities",
                "room_type",
                "city",
                "address",
            ]
            if c in self.stays
        ]
        self.stays["_text"] = self.stays[text_cols].fillna("").astype(str).agg(" ".join, axis=1)
        # Stable row positions let each request slice the one precomputed sparse matrix.
        self.stays = self.stays.reset_index(drop=True)
        self.stays["_row_idx"] = range(len(self.stays))
        self.vectorizer = TfidfVectorizer(
            stop_words="english", max_features=12000, ngram_range=(1, 2), min_df=1
        )
        self.matrix = self.vectorizer.fit_transform(self.stays["_text"].tolist())
        self._city_norm = self.stays["city"].fillna("").map(norm)
        self._state_norm = (
            self.stays.get("state", pd.Series("", index=self.stays.index)).fillna("").map(norm)
        )

    def _dedupe(self, df):
        """Remove duplicate records while keeping the strongest property row."""
        if df.empty:
            return df
        d = df.copy()
        # Prefer stable source identity. Name+city alone can merge distinct hotels.
        prop = (
            d.get("property_id", pd.Series(index=d.index, dtype=object))
            .fillna("")
            .astype(str)
            .str.strip()
        )
        rec = (
            d.get("record_key", pd.Series(index=d.index, dtype=object))
            .fillna("")
            .astype(str)
            .str.strip()
        )
        address = d.get("address", pd.Series(index=d.index, dtype=object)).fillna("").astype(str)
        fallback = d.apply(
            lambda r: "|".join(
                (norm(r.get("property_name")), norm(r.get("city")), norm(r.get("address"))[:60])
            ),
            axis=1,
        )
        d["_property_key"] = [
            (
                "pid:" + v
                if v and v.lower() not in {"nan", "none"}
                else ("rk:" + r if r and r.lower() not in {"nan", "none"} else "fallback:" + f)
            )
            for v, r, f in zip(prop, rec, fallback)
        ]
        rating = pd.to_numeric(d.get("review_rating"), errors="coerce").fillna(0)
        reviews = pd.to_numeric(d.get("review_count"), errors="coerce").fillna(0).clip(upper=10000)
        d["_quality"] = rating * 100 + reviews / 100
        # Prefer the row with the strongest verified property metadata and image.
        d["_quality"] += (
            d.get("image_url", pd.Series(index=d.index, dtype=object))
            .fillna("")
            .astype(str)
            .str.startswith(("http://", "https://"))
            .astype(int)
            * 1000
        )
        return (
            d.sort_values("_quality", ascending=False)
            .drop_duplicates("_property_key")
            .drop(columns=["_property_key", "_quality"], errors="ignore")
        )

    def _target_place(self, city, purpose=None, attraction=None):
        """Find a selected landmark or a useful default landmark for a city."""
        if self.places.empty:
            return None
        p = self.places[self.places["city"].map(norm) == norm(city)].copy()
        if p.empty:
            return None
        query = norm(attraction or "")
        if query and query not in {"no specific attraction", "no specific area"}:
            exact = p[p["name"].map(norm).str.contains(re.escape(query), na=False)]
            if not exact.empty:
                return exact.iloc[0].to_dict()
            # match a key phrase in the user's selected attraction
            words = [w for w in query.split() if len(w) > 3]
            if words:
                scored = p["name"].map(lambda n: sum(w in norm(n) for w in words))
                if scored.max() > 0:
                    return p.loc[scored.idxmax()].to_dict()
        if norm(city) == "ujjain":
            temple = p[p["name"].map(norm).str.contains("mahakaleshwar", na=False)]
            if not temple.empty:
                return temple.iloc[0].to_dict()
        if norm(city) == "goa" and (not attraction or "beach" in norm(attraction)):
            beaches = p[p["category"].map(norm).str.contains("beach", na=False)]
            if not beaches.empty:
                return beaches.iloc[0].to_dict()
        if purpose and norm(purpose) in {
            "temple darshan",
            "religious visit",
            "pilgrimage",
            "mahakaleshwar darshan",
            "other temple visits",
        }:
            temple = p[p["category"].map(norm).str.contains("temple|religious|worship", na=False)]
            if not temple.empty:
                return temple.iloc[0].to_dict()
        return None

    def _semantic_similarity(self, query, texts, row_ids=None):
        """Return semantic similarities in [0, 1], or None when optional ML is unavailable."""
        if not query or not texts:
            return None
        if not self.semantic_enabled:
            return None
        try:
            if self.semantic_model is None:
                from sentence_transformers import SentenceTransformer

                self.semantic_model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
            if self._semantic_embeddings is None:
                self._semantic_embeddings = self.semantic_model.encode(
                    self.stays["_text"].fillna("").astype(str).tolist(),
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )
            q_emb = self.semantic_model.encode(
                [query], normalize_embeddings=True, convert_to_numpy=True
            )
            # Use cached corpus embeddings; never re-encode every property's text per request.
            ids = row_ids if row_ids is not None else np.arange(len(texts))
            sims = self._semantic_embeddings[ids] @ q_emb[0]
            return ((sims + 1.0) / 2.0).clip(0.0, 1.0)
        except Exception as exc:
            # Keep Roamly fully usable offline or without the optional model installed.
            self.semantic_error = str(exc)
            return None

    def _score(
        self,
        df,
        query,
        preferences,
        property_type,
        target=None,
        radius_km=1,
        include_breakdown=True,
    ):
        """Calculate the weighted fit score and its explanation for each row."""
        """Vectorized weighted-fit score over a precomputed TF-IDF corpus slice."""
        if df.empty:
            return df
        d = df.copy()
        n = len(d)
        row_ids = d["_row_idx"].to_numpy(dtype=int) if "_row_idx" in d.columns else None
        tfidf_sims = np.zeros(n, dtype=float)
        semantic_sims = None
        if self.vectorizer is not None and query.strip():
            qv = self.vectorizer.transform([query])
            corpus_slice = (
                self.matrix[row_ids]
                if row_ids is not None
                else self.vectorizer.transform(d["_text"].fillna("").astype(str).tolist())
            )
            tfidf_sims = cosine_similarity(qv, corpus_slice).ravel()
            if self.semantic_enabled:
                semantic_sims = self._semantic_similarity(
                    query, d["_text"].fillna("").astype(str).tolist(), row_ids
                )
        factors = {}
        if target and all(target.get(k) is not None for k in ("latitude", "longitude")):
            lat = pd.to_numeric(d.get("latitude"), errors="coerce").to_numpy(dtype=float)
            lon = pd.to_numeric(d.get("longitude"), errors="coerce").to_numpy(dtype=float)
            valid = np.isfinite(lat) & np.isfinite(lon)
            if valid.any():
                lat2, lon2 = math.radians(float(target["latitude"])), math.radians(
                    float(target["longitude"])
                )
                p1 = np.radians(lat)
                dp = lat2 - p1
                dl = lon2 - np.radians(lon)
                a = np.sin(dp / 2) ** 2 + np.cos(p1) * math.cos(lat2) * np.sin(dl / 2) ** 2
                dist = 2 * 6371.0088 * np.arcsin(np.sqrt(np.clip(a, 0, 1)))
                radius = max(float(radius_km or 1), 0.5)
                location_values = np.maximum(0.0, 1.0 - dist / radius)
                location_values[~valid] = np.nan
                factors["location"] = (location_values, WEIGHTS["location"])
        if query.strip():
            text_present = d["_text"].fillna("").astype(str).str.strip().ne("").to_numpy()
            pref_values = (
                tfidf_sims if semantic_sims is None else (0.25 * tfidf_sims + 0.75 * semantic_sims)
            )
            pref_values = np.clip(pref_values, 0, 1)
            pref_values[~text_present] = np.nan
            factors["preference"] = (pref_values, WEIGHTS["preference"])
        if property_type:
            wanted = norm(property_type)
            actual = d.get("property_type", pd.Series("", index=d.index)).fillna("").map(norm)
            vals = np.array(
                [1.0 if wanted in x or x in wanted else 0.0 for x in actual], dtype=float
            )
            vals[actual.eq("").to_numpy()] = np.nan
            factors["property_type"] = (vals, WEIGHTS["property_type"])
        rating = pd.to_numeric(
            d.get("review_rating", pd.Series(np.nan, index=d.index)), errors="coerce"
        ).to_numpy(dtype=float)
        rating_values = np.clip(rating, 0, 10) / 10.0
        rating_values[~np.isfinite(rating)] = np.nan
        factors["rating"] = (rating_values, WEIGHTS["rating"])
        requested = [
            (p, AMENITY_COLUMNS[norm(p)]) for p in (preferences or []) if norm(p) in AMENITY_COLUMNS
        ]
        if requested:
            sums = np.zeros(n, dtype=float)
            counts = np.zeros(n, dtype=float)
            for _, col in requested:
                vals = d.get(col, pd.Series(np.nan, index=d.index))
                known = vals.notna().to_numpy()
                values = (
                    vals.fillna(0)
                    .astype(str)
                    .str.strip()
                    .str.lower()
                    .isin({"1", "1.0", "true", "yes"})
                    .to_numpy(dtype=float)
                )
                sums += values * known
                counts += known
            amenity_values = np.divide(sums, counts, out=np.full(n, np.nan), where=counts > 0)
            factors["amenities"] = (amenity_values, WEIGHTS["amenities"])
        reviews = pd.to_numeric(
            d.get("review_count", pd.Series(np.nan, index=d.index)), errors="coerce"
        ).to_numpy(dtype=float)
        review_values = np.log1p(np.maximum(0, np.nan_to_num(reviews, nan=0))) / math.log1p(500)
        review_values = np.clip(review_values, 0, 1)
        review_values[~np.isfinite(reviews)] = np.nan
        factors["review_confidence"] = (review_values, WEIGHTS["review_confidence"])

        numerator = np.zeros(n, dtype=float)
        denominator = np.zeros(n, dtype=float)
        for values, weight in factors.values():
            valid = np.isfinite(values)
            numerator[valid] += values[valid] * weight
            denominator[valid] += weight
        scores = np.divide(numerator, denominator, out=np.zeros(n), where=denominator > 0)
        d["recommendation_score"] = scores
        d["score_coverage"] = denominator / 100.0

        labels = {
            "location": "Location and proximity",
            "preference": "Semantic preference match",
            "property_type": "Property type",
            "rating": "Guest rating",
            "amenities": "Requested amenities",
            "review_confidence": "Review confidence",
        }
        if include_breakdown:
            breakdowns = []
            for i in range(n):
                detail = {}
                for key, (values, weight) in factors.items():
                    value = values[i]
                    if not np.isfinite(value):
                        continue
                    contribution = (value * weight / denominator[i]) * 100 if denominator[i] else 0
                    detail[key] = {
                        "label": labels[key],
                        "value": round(float(value), 4),
                        "weight": weight,
                        "contribution": round(float(contribution), 2),
                        "raw_points": round(float(value * weight), 2),
                    }
                breakdowns.append(
                    {
                        "factors": detail,
                        "available_weight": float(denominator[i]),
                        "missing_weight": float(100 - denominator[i]),
                        "coverage": round(float(denominator[i] / 100), 4),
                        "method": (
                            "Sentence Transformer + TF-IDF"
                            if semantic_sims is not None
                            else "TF-IDF fallback"
                        ),
                        "formula": "Final score = sum(factor score × factor weight) / sum(available factor weights)",
                    }
                )
            d["score_breakdown"] = breakdowns
        return d.sort_values("recommendation_score", ascending=False)

    def recommend_stays(
        self,
        city,
        property_type=None,
        preferences=None,
        purpose=None,
        attraction=None,
        radius_km=1,
        limit=10,
        travel_context=None,
    ):
        """Return the best matching stays for one selected destination."""
        city_key = norm(city)
        # Curated destination aliases bridge familiar display names to the source catalogue.
        # The historical source spells Kochi as "Cochin"; keep the UI name modern and readable.
        city_aliases = {"kochi": "cochin"}
        city_key = city_aliases.get(city_key, city_key)
        city_mask = self._city_norm.eq(city_key)
        state_mask = self._state_norm.eq(city_key)
        d = self.stays[city_mask | state_mask].copy()
        if city_key == "srinagar" and "state" in d.columns:
            state_norm = d["state"].map(norm)
            d = d[state_norm.isin({"jammu kashmir", "jammu and kashmir"})].copy()
        if d.empty:
            return []
        effective = list(preferences or [])
        if norm(city) in {
            "ujjain",
            "goa",
            "varanasi",
            "haridwar",
            "ayodhya",
            "mathura",
            "vrindavan",
        }:
            effective = [p for p in effective if norm(p) not in {"mountain view", "mountain views"}]
        if norm(city) not in {"goa", "puri", "varkala", "kovalam", "gokarna", "alleppey"}:
            effective = [
                p for p in effective if norm(p) not in {"beach access", "near beach", "beachfront"}
            ]
        d = self._dedupe(d)
        target = self._target_place(city, purpose, attraction)
        context_terms = [str(v) for v in (travel_context or {}).values() if v]
        query = " ".join(
            [
                str(purpose or ""),
                str(attraction or ""),
                str(property_type or ""),
                " ".join(effective),
                " ".join(context_terms),
            ]
        )
        d = self._score(d, query, effective, property_type, target, radius_km)
        if target:
            d["distance_km"] = d.apply(
                lambda r: haversine_km(
                    r.get("latitude"),
                    r.get("longitude"),
                    target.get("latitude"),
                    target.get("longitude"),
                ),
                axis=1,
            )
            radius = max(float(radius_km or 1), 0.5)
            inside = d[d["distance_km"].notna() & (d["distance_km"] <= radius)]
            if not inside.empty:
                d = inside
            d = d.sort_values(
                ["recommendation_score", "distance_km"], ascending=[False, True], na_position="last"
            )
            d.attrs["target_place"] = target
        else:
            d = d.sort_values("recommendation_score", ascending=False)
        d = d.head(limit).copy().drop(columns=["_text"], errors="ignore")
        d = d.where(pd.notna(d), None)
        return d.to_dict("records")

    def recommend_destinations(
        self,
        property_type=None,
        preferences=None,
        purpose=None,
        limit=10,
        travel_context=None,
        _scored=None,
    ):
        """Rank destinations from available stay evidence plus the traveller's context."""
        if self.stays.empty:
            return []
        d = _scored.copy() if _scored is not None else self._dedupe(self.stays)
        if "_text" not in d:
            text_cols = [
                c
                for c in [
                    "property_name",
                    "property_type",
                    "hotel_description",
                    "hotel_facilities",
                    "city",
                    "state",
                    "country",
                ]
                if c in d
            ]
            d["_text"] = d[text_cols].fillna("").astype(str).agg(" ".join, axis=1)
        context = travel_context or {}
        # Keep hotel-text relevance separate from broad trip-planning answers.
        # Words such as "North India", "3-4 days" and "family" are not hotel
        # description keywords and previously diluted TF-IDF similarity.
        query = " ".join(
            [str(purpose or ""), str(property_type or ""), " ".join(preferences or [])]
        ).strip()
        if _scored is None:
            d = self._score(d, query, preferences or [], property_type, include_breakdown=False)
        # Prefer destinations with a small minimum inventory to avoid surfacing
        # one-record localities as top recommendations.
        # Grouping still retains the unmapped source rows.
        # Prefer a real destination_id, but retain valid city/state rows when source mapping is missing.
        group_cols = [c for c in ["city", "state", "country"] if c in d.columns]
        grouped = (
            d.groupby(group_cols, dropna=False)
            .agg(
                match_score=("recommendation_score", "mean"),
                matching_stays=("property_name", "count"),
                score_coverage=("score_coverage", "mean"),
            )
            .reset_index()
        )
        grouped["city"] = grouped.get("city", pd.Series(index=grouped.index, dtype=object)).fillna(
            ""
        )
        grouped = grouped[grouped["city"].astype(str).str.strip() != ""].copy()
        if (grouped["matching_stays"] >= 3).any():
            grouped = grouped[grouped["matching_stays"] >= 3].copy()
        # Lightweight geographic/context reranking makes the two discovery modes useful
        # even before Roamly has enough user-feedback data to train a learned ranker.
        context_scores = []
        north = {
            "himachal pradesh",
            "uttarakhand",
            "jammu and kashmir",
            "ladakh",
            "punjab",
            "haryana",
            "delhi",
            "uttar pradesh",
        }
        south = {"tamil nadu", "kerala", "karnataka", "andhra pradesh", "telangana"}
        west = {"goa", "maharashtra", "gujarat", "rajasthan"}
        east = {
            "west bengal",
            "odisha",
            "bihar",
            "jharkhand",
            "assam",
            "meghalaya",
            "sikkim",
            "arunachal pradesh",
            "nagaland",
            "manipur",
            "mizoram",
            "tripura",
        }
        region_states = {
            "north india": north,
            "south india": south,
            "west india": west,
            "east and northeast india": east,
        }
        hill_cities = {
            "manali",
            "shimla",
            "ooty",
            "mussoorie",
            "srinagar",
            "darjeeling",
            "munnar",
            "gangtok",
            "nainital",
            "dharamshala",
        }
        beach_cities = {
            "goa",
            "puri",
            "varkala",
            "kovalam",
            "gokarna",
            "alleppey",
            "pondicherry",
            "digha",
        }
        heritage_cities = {
            "ujjain",
            "varanasi",
            "jaipur",
            "agra",
            "ayodhya",
            "mathura",
            "vrindavan",
            "amritsar",
            "khajuraho",
        }
        landscape = norm(context.get("landscape", ""))
        region = norm(context.get("region", ""))
        climate = norm(context.get("climate", ""))
        purpose_key = norm(purpose or context.get("purpose", ""))
        companions = norm(context.get("companions", ""))
        pace = norm(context.get("pace", ""))
        duration = norm(context.get("duration", ""))
        travel_month = norm(context.get("travel_month", ""))
        # Coarse seasonality and trip-length suitability are transparent heuristics,
        # not live weather forecasts or itinerary-duration calculations.
        hill_cities = hill_cities | {"nainital", "gangtok", "dharamshala"}
        short_break_cities = heritage_cities | {
            "agra",
            "amritsar",
            "rishikesh",
            "haridwar",
            "jaipur",
            "mathura",
            "vrindavan",
        }
        extended_trip_cities = hill_cities | beach_cities | {"kerala", "sikkim", "ladakh"}
        for _, row in grouped.iterrows():
            city_key, state_key = norm(row.get("city")), norm(row.get("state"))
            parts = []
            if region in region_states:
                parts.append(1.0 if state_key in region_states[region] else 0.0)
            if "mountain" in landscape or "hill station" in landscape:
                parts.append(
                    1.0
                    if city_key in hill_cities
                    or state_key
                    in {"himachal pradesh", "uttarakhand", "sikkim", "jammu and kashmir", "ladakh"}
                    else 0.15
                )
            elif "beach" in landscape or "coastline" in landscape:
                parts.append(
                    1.0
                    if city_key in beach_cities or state_key in {"goa", "kerala", "odisha"}
                    else 0.15
                )
            elif "historic" in landscape or "temple" in landscape:
                parts.append(1.0 if city_key in heritage_cities else 0.35)
            elif "forest" in landscape or "lake" in landscape or "greenery" in landscape:
                parts.append(0.85 if city_key in hill_cities else 0.45)
            if "cool weather" in climate:
                parts.append(
                    1.0
                    if city_key in hill_cities
                    or state_key
                    in {"himachal pradesh", "uttarakhand", "sikkim", "jammu and kashmir"}
                    else 0.2
                )
            elif "warm and sunny" in climate:
                parts.append(
                    0.9
                    if city_key in beach_cities or state_key in {"goa", "kerala", "rajasthan"}
                    else 0.5
                )
            # Purpose adds a destination-level signal even when the traveller
            # did not explicitly choose a landscape.
            if any(x in purpose_key for x in ("beach", "coast", "nightlife")):
                parts.append(
                    1.0
                    if city_key in beach_cities or state_key in {"goa", "kerala", "odisha"}
                    else 0.2
                )
            elif any(x in purpose_key for x in ("temple", "heritage", "culture", "sightseeing")):
                parts.append(1.0 if city_key in heritage_cities else 0.45)
            elif any(x in purpose_key for x in ("adventure", "outdoors", "nature", "mountain")):
                parts.append(
                    1.0
                    if city_key in hill_cities
                    or state_key in {"himachal pradesh", "uttarakhand", "sikkim", "ladakh"}
                    else 0.45
                )
            elif "romantic" in purpose_key:
                parts.append(0.85 if city_key in hill_cities or city_key in beach_cities else 0.55)
            # A slower trip benefits from destinations with a meaningful
            # stay inventory; fast-paced trips are less restrictive.
            if "family" in companions:
                parts.append(
                    0.85
                    if city_key in heritage_cities
                    or city_key in beach_cities
                    or city_key in hill_cities
                    else 0.55
                )
            if "packed" in pace:
                parts.append(
                    0.8 if city_key in heritage_cities or city_key in beach_cities else 0.6
                )
            elif "slow" in pace:
                parts.append(0.85 if city_key in hill_cities or city_key in beach_cities else 0.6)
            # Duration is considered only as a broad trip-shape preference.
            # We do not infer travel times or claim a destination can be "completed" in X days.
            if duration:
                if "weekend" in duration or "1 2 nights" in duration:
                    parts.append(0.9 if city_key in short_break_cities else 0.65)
                elif "3 4 days" in duration:
                    parts.append(
                        0.9
                        if city_key in short_break_cities
                        or city_key in hill_cities
                        or city_key in beach_cities
                        else 0.7
                    )
                elif any(x in duration for x in ("5 7 days", "8 10 days", "more than 10 days")):
                    parts.append(0.9 if city_key in extended_trip_cities else 0.65)
            # Quarter-level season fit is a light prior, because the UI asks for
            # a quarter rather than exact dates and no live weather feed is connected.
            if travel_month and travel_month != "dates are flexible":
                if travel_month == "october december":
                    season_score = (
                        0.9
                        if city_key in heritage_cities or city_key in beach_cities
                        else (0.8 if city_key in hill_cities else 0.65)
                    )
                elif travel_month == "january march":
                    season_score = (
                        0.9
                        if city_key in heritage_cities or city_key in beach_cities
                        else (0.75 if city_key in hill_cities else 0.65)
                    )
                elif travel_month == "april june":
                    season_score = (
                        0.95
                        if city_key in hill_cities
                        else (0.65 if city_key in heritage_cities else 0.7)
                    )
                else:  # July-September: avoid claiming monsoon-safe conditions.
                    season_score = 0.7 if city_key in hill_cities else 0.6
                parts.append(season_score)
            context_scores.append(sum(parts) / len(parts) if parts else None)
        grouped["context_match"] = context_scores
        has_context = any(v is not None for v in context_scores)
        if has_context:
            grouped["base_match_score"] = grouped["match_score"]
            grouped["match_score"] = grouped.apply(
                lambda r: 0.75 * float(r["match_score"])
                + 0.25 * (float(r["context_match"]) if pd.notna(r["context_match"]) else 0.5),
                axis=1,
            )
        out = grouped.sort_values(["match_score", "matching_stays"], ascending=[False, False]).head(
            limit
        )
        return out.where(pd.notna(out), None).to_dict("records")

    def recommend_complete_trip(
        self, property_type=None, preferences=None, purpose=None, limit=5, travel_context=None
    ):
        """Score the stay corpus once and reuse that ranking for destination and stay cards."""
        effective = list(preferences or [])
        query = " ".join(
            [str(purpose or ""), str(property_type or ""), " ".join(effective)]
        ).strip()
        ranked = self._score(
            self._dedupe(self.stays), query, effective, property_type, include_breakdown=False
        )
        destinations = self.recommend_destinations(
            property_type, preferences, purpose, limit, travel_context, _scored=ranked
        )
        if not destinations:
            return []
        results = []
        for dest in destinations:
            city_key, state_key = norm(dest.get("city")), norm(dest.get("state"))
            city_series = ranked["city"].fillna("").map(norm)
            state_series = (
                ranked.get("state", pd.Series("", index=ranked.index)).fillna("").map(norm)
            )
            subset = ranked[city_series.eq(city_key) & state_series.eq(state_key)].head(3).copy()
            subset = subset.drop(columns=["_text", "_row_idx"], errors="ignore")
            subset = subset.where(pd.notna(subset), None)
            results.append({"destination": dest, "recommended_stays": subset.to_dict("records")})
        return results
