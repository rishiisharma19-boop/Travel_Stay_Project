"""Recommendation logic for Roamly.

The engine uses the stay information stored in SQLite. TF-IDF is the
default text-matching method. Sentence Transformers can be enabled as an
optional extra, but the application does not need it to run.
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


PROJECT_ROOT = Path(__file__).resolve().parent
DEFAULT_DATABASE_PATH = PROJECT_ROOT / "travel_stay.db"


# Each preference is connected to the matching database column.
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


# These weights add up to 100.
# A factor is counted only when the request asks for it and the stay has
# enough information to calculate that part of the score.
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
    text = unicodedata.normalize("NFKD", str(value or ""))

    # Remove accent marks so, for example, accented and plain letters match.
    text = "".join(
        character
        for character in text
        if not unicodedata.combining(character)
    )

    text = text.casefold()
    return re.sub(r"[^a-z0-9]+", " ", text).strip()


def haversine_km(latitude_1, longitude_1, latitude_2, longitude_2):
    """Calculate the straight-line distance between two coordinate points."""
    coordinates = (
        latitude_1,
        longitude_1,
        latitude_2,
        longitude_2,
    )

    if any(pd.isna(value) for value in coordinates):
        return None

    earth_radius_km = 6371.0088

    latitude_1 = math.radians(float(latitude_1))
    latitude_2 = math.radians(float(latitude_2))

    latitude_difference = latitude_2 - latitude_1
    longitude_difference = math.radians(
        float(longitude_2) - float(longitude_1)
    )

    haversine_value = (
        math.sin(latitude_difference / 2) ** 2
        + math.cos(latitude_1)
        * math.cos(latitude_2)
        * math.sin(longitude_difference / 2) ** 2
    )

    return 2 * earth_radius_km * math.asin(math.sqrt(haversine_value))


class TravelRecommendationEngine:
    """Load stay data and rank destinations and accommodation options."""

    def __init__(self, db_path=DEFAULT_DATABASE_PATH):
        self.db_path = Path(db_path)

        # The semantic model is optional. TF-IDF remains the fallback.
        self.semantic_model = None
        self.semantic_error = None
        self.semantic_enabled = (
            os.getenv("ROAMLY_ENABLE_SEMANTIC", "0").strip() == "1"
        )

        self.reload()

    def reload(self):
        """Read database tables and prepare the text search index."""
        self.semantic_model = None
        self.semantic_error = None
        self._semantic_embeddings = None

        with sqlite3.connect(self.db_path) as connection:
            self.stays = pd.read_sql_query(
                "SELECT * FROM stays",
                connection,
            )

            self.destinations = pd.read_sql_query(
                "SELECT * FROM destinations",
                connection,
            )

            try:
                self.places = pd.read_sql_query(
                    "SELECT * FROM places",
                    connection,
                )
            except Exception:
                # The places table may not exist in an older database.
                self.places = pd.DataFrame()

        if self.stays.empty:
            self.vectorizer = None
            self.matrix = None
            return

        text_columns = [
            column
            for column in [
                "property_name",
                "property_type",
                "hotel_brand",
                "hotel_description",
                "hotel_facilities",
                "room_type",
                "city",
                "address",
            ]
            if column in self.stays.columns
        ]

        # Combine useful property details into one searchable text field.
        self.stays["_text"] = (
            self.stays[text_columns]
            .fillna("")
            .astype(str)
            .agg(" ".join, axis=1)
        )

        self.stays = self.stays.reset_index(drop=True)

        # Row numbers connect each filtered DataFrame to the prebuilt matrix.
        self.stays["_row_idx"] = range(len(self.stays))

        self.vectorizer = TfidfVectorizer(
            stop_words="english",
            max_features=12000,
            ngram_range=(1, 2),
            min_df=1,
        )

        self.matrix = self.vectorizer.fit_transform(
            self.stays["_text"].tolist()
        )

        self._city_norm = self.stays["city"].fillna("").map(norm)

        state_values = self.stays.get(
            "state",
            pd.Series("", index=self.stays.index),
        )
        self._state_norm = state_values.fillna("").map(norm)

    def _dedupe(self, stays):
        """Remove duplicate property records and keep the best available row."""
        if stays.empty:
            return stays

        unique_stays = stays.copy()

        property_ids = unique_stays.get(
            "property_id",
            pd.Series(index=unique_stays.index, dtype=object),
        ).fillna("").astype(str).str.strip()

        record_keys = unique_stays.get(
            "record_key",
            pd.Series(index=unique_stays.index, dtype=object),
        ).fillna("").astype(str).str.strip()

        # Name, city and part of the address are used only when no source ID
        # is available. Name and city alone can merge different hotels.
        fallback_keys = unique_stays.apply(
            lambda row: "|".join((
                norm(row.get("property_name")),
                norm(row.get("city")),
                norm(row.get("address"))[:60],
            )),
            axis=1,
        )

        property_keys = []

        for property_id, record_key, fallback_key in zip(
            property_ids,
            record_keys,
            fallback_keys,
        ):
            if property_id and property_id.lower() not in {"nan", "none"}:
                property_keys.append("pid:" + property_id)
            elif record_key and record_key.lower() not in {"nan", "none"}:
                property_keys.append("rk:" + record_key)
            else:
                property_keys.append("fallback:" + fallback_key)

        unique_stays["_property_key"] = property_keys

        ratings = pd.to_numeric(
            unique_stays.get("review_rating"),
            errors="coerce",
        ).fillna(0)

        review_counts = pd.to_numeric(
            unique_stays.get("review_count"),
            errors="coerce",
        ).fillna(0).clip(upper=10000)

        # Rating and review count help us choose the stronger duplicate row.
        unique_stays["_quality"] = ratings * 100 + review_counts / 100

        image_values = unique_stays.get(
            "image_url",
            pd.Series(index=unique_stays.index, dtype=object),
        )

        has_property_image = (
            image_values
            .fillna("")
            .astype(str)
            .str.startswith(("http://", "https://"))
        )

        unique_stays["_quality"] += has_property_image.astype(int) * 1000

        return (
            unique_stays
            .sort_values("_quality", ascending=False)
            .drop_duplicates("_property_key")
            .drop(
                columns=["_property_key", "_quality"],
                errors="ignore",
            )
        )

    def _target_place(self, city, purpose=None, attraction=None):
        """Find the landmark used to calculate stay distances."""
        if self.places.empty:
            return None

        city_places = self.places[
            self.places["city"].map(norm) == norm(city)
        ].copy()

        if city_places.empty:
            return None

        attraction_query = norm(attraction or "")

        if attraction_query and attraction_query not in {
            "no specific attraction",
            "no specific area",
        }:
            exact_matches = city_places[
                city_places["name"]
                .map(norm)
                .str.contains(re.escape(attraction_query), na=False)
            ]

            if not exact_matches.empty:
                return exact_matches.iloc[0].to_dict()

            # Try matching longer words from the attraction name.
            important_words = [
                word
                for word in attraction_query.split()
                if len(word) > 3
            ]

            if important_words:
                word_scores = city_places["name"].map(
                    lambda name: sum(
                        word in norm(name)
                        for word in important_words
                    )
                )

                if word_scores.max() > 0:
                    return city_places.loc[
                        word_scores.idxmax()
                    ].to_dict()

        if norm(city) == "ujjain":
            mahakaleshwar = city_places[
                city_places["name"]
                .map(norm)
                .str.contains("mahakaleshwar", na=False)
            ]

            if not mahakaleshwar.empty:
                return mahakaleshwar.iloc[0].to_dict()

        if norm(city) == "goa" and (
            not attraction or "beach" in norm(attraction)
        ):
            beaches = city_places[
                city_places["category"]
                .map(norm)
                .str.contains("beach", na=False)
            ]

            if not beaches.empty:
                return beaches.iloc[0].to_dict()

        religious_purposes = {
            "temple darshan",
            "religious visit",
            "pilgrimage",
            "mahakaleshwar darshan",
            "other temple visits",
        }

        if purpose and norm(purpose) in religious_purposes:
            temples = city_places[
                city_places["category"]
                .map(norm)
                .str.contains("temple|religious|worship", na=False)
            ]

            if not temples.empty:
                return temples.iloc[0].to_dict()

        return None

    def _semantic_similarity(self, query, texts, row_ids=None):
        """Get optional Sentence Transformer scores between zero and one."""
        if not query or not texts:
            return None

        if not self.semantic_enabled:
            return None

        try:
            if self.semantic_model is None:
                from sentence_transformers import SentenceTransformer

                self.semantic_model = SentenceTransformer(
                    "sentence-transformers/all-MiniLM-L6-v2"
                )

            if self._semantic_embeddings is None:
                self._semantic_embeddings = self.semantic_model.encode(
                    self.stays["_text"].fillna("").astype(str).tolist(),
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )

            query_embedding = self.semantic_model.encode(
                [query],
                normalize_embeddings=True,
                convert_to_numpy=True,
            )

            # Use cached stay embeddings instead of encoding every property
            # again for every recommendation request.
            if row_ids is not None:
                selected_rows = row_ids
            else:
                selected_rows = np.arange(len(texts))

            similarities = (
                self._semantic_embeddings[selected_rows]
                @ query_embedding[0]
            )

            return ((similarities + 1.0) / 2.0).clip(0.0, 1.0)

        except Exception as error:
            # Roamly should continue working even when the optional model
            # cannot be downloaded or loaded.
            self.semantic_error = str(error)
            return None

    def _score(
        self,
        stays,
        query,
        preferences,
        property_type,
        target=None,
        radius_km=1,
        include_breakdown=True,
    ):
        """Calculate the weighted match score for each property."""
        if stays.empty:
            return stays

        scored_stays = stays.copy()
        row_count = len(scored_stays)

        if "_row_idx" in scored_stays.columns:
            row_ids = scored_stays["_row_idx"].to_numpy(dtype=int)
        else:
            row_ids = None

        tfidf_scores = np.zeros(row_count, dtype=float)
        semantic_scores = None

        if self.vectorizer is not None and query.strip():
            query_vector = self.vectorizer.transform([query])

            if row_ids is not None:
                stay_vectors = self.matrix[row_ids]
            else:
                stay_text = (
                    scored_stays["_text"]
                    .fillna("")
                    .astype(str)
                    .tolist()
                )
                stay_vectors = self.vectorizer.transform(stay_text)

            tfidf_scores = cosine_similarity(
                query_vector,
                stay_vectors,
            ).ravel()

            if self.semantic_enabled:
                semantic_scores = self._semantic_similarity(
                    query,
                    scored_stays["_text"].fillna("").astype(str).tolist(),
                    row_ids,
                )

        # Each factor contains its calculated values and its weight.
        score_factors = {}

        # 1. Location score
        if target and all(
            target.get(column) is not None
            for column in ("latitude", "longitude")
        ):
            latitudes = pd.to_numeric(
                scored_stays.get("latitude"),
                errors="coerce",
            ).to_numpy(dtype=float)

            longitudes = pd.to_numeric(
                scored_stays.get("longitude"),
                errors="coerce",
            ).to_numpy(dtype=float)

            valid_coordinates = (
                np.isfinite(latitudes)
                & np.isfinite(longitudes)
            )

            if valid_coordinates.any():
                target_latitude = math.radians(
                    float(target["latitude"])
                )
                target_longitude = math.radians(
                    float(target["longitude"])
                )

                property_latitudes = np.radians(latitudes)
                latitude_difference = (
                    target_latitude - property_latitudes
                )
                longitude_difference = (
                    target_longitude - np.radians(longitudes)
                )

                haversine_values = (
                    np.sin(latitude_difference / 2) ** 2
                    + np.cos(property_latitudes)
                    * math.cos(target_latitude)
                    * np.sin(longitude_difference / 2) ** 2
                )

                distances = (
                    2
                    * 6371.0088
                    * np.arcsin(
                        np.sqrt(np.clip(haversine_values, 0, 1))
                    )
                )

                search_radius = max(float(radius_km or 1), 0.5)
                location_scores = np.maximum(
                    0.0,
                    1.0 - distances / search_radius,
                )

                location_scores[~valid_coordinates] = np.nan

                score_factors["location"] = (
                    location_scores,
                    WEIGHTS["location"],
                )

        # 2. Preference score
        if query.strip():
            has_property_text = (
                scored_stays["_text"]
                .fillna("")
                .astype(str)
                .str.strip()
                .ne("")
                .to_numpy()
            )

            if semantic_scores is None:
                preference_scores = tfidf_scores
            else:
                preference_scores = (
                    0.25 * tfidf_scores
                    + 0.75 * semantic_scores
                )

            preference_scores = np.clip(
                preference_scores,
                0,
                1,
            )
            preference_scores[~has_property_text] = np.nan

            score_factors["preference"] = (
                preference_scores,
                WEIGHTS["preference"],
            )

        # 3. Property type score
        if property_type:
            wanted_type = norm(property_type)

            actual_types = scored_stays.get(
                "property_type",
                pd.Series("", index=scored_stays.index),
            ).fillna("").map(norm)

            type_scores = np.array([
                1.0 if wanted_type in actual or actual in wanted_type else 0.0
                for actual in actual_types
            ], dtype=float)

            type_scores[actual_types.eq("").to_numpy()] = np.nan

            score_factors["property_type"] = (
                type_scores,
                WEIGHTS["property_type"],
            )

        # 4. Guest rating score
        ratings = pd.to_numeric(
            scored_stays.get(
                "review_rating",
                pd.Series(np.nan, index=scored_stays.index),
            ),
            errors="coerce",
        ).to_numpy(dtype=float)

        rating_scores = np.clip(ratings, 0, 10) / 10.0
        rating_scores[~np.isfinite(ratings)] = np.nan

        score_factors["rating"] = (
            rating_scores,
            WEIGHTS["rating"],
        )

        # 5. Requested amenities score
        requested_amenities = [
            (preference, AMENITY_COLUMNS[norm(preference)])
            for preference in (preferences or [])
            if norm(preference) in AMENITY_COLUMNS
        ]

        if requested_amenities:
            amenity_totals = np.zeros(row_count, dtype=float)
            known_amenities = np.zeros(row_count, dtype=float)

            for _preference, column_name in requested_amenities:
                amenity_values = scored_stays.get(
                    column_name,
                    pd.Series(np.nan, index=scored_stays.index),
                )

                known_values = amenity_values.notna().to_numpy()

                has_amenity = (
                    amenity_values
                    .fillna(0)
                    .astype(str)
                    .str.strip()
                    .str.lower()
                    .isin({"1", "1.0", "true", "yes"})
                    .to_numpy(dtype=float)
                )

                amenity_totals += has_amenity * known_values
                known_amenities += known_values

            amenity_scores = np.divide(
                amenity_totals,
                known_amenities,
                out=np.full(row_count, np.nan),
                where=known_amenities > 0,
            )

            score_factors["amenities"] = (
                amenity_scores,
                WEIGHTS["amenities"],
            )

        # 6. Review confidence score
        review_counts = pd.to_numeric(
            scored_stays.get(
                "review_count",
                pd.Series(np.nan, index=scored_stays.index),
            ),
            errors="coerce",
        ).to_numpy(dtype=float)

        review_scores = (
            np.log1p(np.maximum(0, np.nan_to_num(review_counts, nan=0)))
            / math.log1p(500)
        )

        review_scores = np.clip(review_scores, 0, 1)
        review_scores[~np.isfinite(review_counts)] = np.nan

        score_factors["review_confidence"] = (
            review_scores,
            WEIGHTS["review_confidence"],
        )

        # Add only the factors that have enough data for the current stay.
        total_points = np.zeros(row_count, dtype=float)
        available_weight = np.zeros(row_count, dtype=float)

        for factor_values, factor_weight in score_factors.values():
            valid_scores = np.isfinite(factor_values)

            total_points[valid_scores] += (
                factor_values[valid_scores] * factor_weight
            )
            available_weight[valid_scores] += factor_weight

        final_scores = np.divide(
            total_points,
            available_weight,
            out=np.zeros(row_count),
            where=available_weight > 0,
        )

        scored_stays["recommendation_score"] = final_scores
        scored_stays["score_coverage"] = available_weight / 100.0

        factor_labels = {
            "location": "Location and proximity",
            "preference": "Semantic preference match",
            "property_type": "Property type",
            "rating": "Guest rating",
            "amenities": "Requested amenities",
            "review_confidence": "Review confidence",
        }

        if include_breakdown:
            breakdowns = []

            for row_number in range(row_count):
                factor_details = {}

                for factor_name, (values, weight) in score_factors.items():
                    factor_value = values[row_number]

                    if not np.isfinite(factor_value):
                        continue

                    if available_weight[row_number]:
                        contribution = (
                            factor_value
                            * weight
                            / available_weight[row_number]
                        ) * 100
                    else:
                        contribution = 0

                    factor_details[factor_name] = {
                        "label": factor_labels[factor_name],
                        "value": round(float(factor_value), 4),
                        "weight": weight,
                        "contribution": round(float(contribution), 2),
                        "raw_points": round(
                            float(factor_value * weight),
                            2,
                        ),
                    }

                breakdowns.append({
                    "factors": factor_details,
                    "available_weight": float(
                        available_weight[row_number]
                    ),
                    "missing_weight": float(
                        100 - available_weight[row_number]
                    ),
                    "coverage": round(
                        float(available_weight[row_number] / 100),
                        4,
                    ),
                    "method": (
                        "Sentence Transformer + TF-IDF"
                        if semantic_scores is not None
                        else "TF-IDF fallback"
                    ),
                    "formula": (
                        "Final score = sum(factor score × factor weight) "
                        "/ sum(available factor weights)"
                    ),
                })

            scored_stays["score_breakdown"] = breakdowns

        return scored_stays.sort_values(
            "recommendation_score",
            ascending=False,
        )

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
        """Return the best accommodation matches for one selected city."""
        city_key = norm(city)

        # The source dataset uses the older name Cochin for modern-day Kochi.
        city_aliases = {"kochi": "cochin"}
        city_key = city_aliases.get(city_key, city_key)

        city_matches = self._city_norm.eq(city_key)
        state_matches = self._state_norm.eq(city_key)

        matching_stays = self.stays[
            city_matches | state_matches
        ].copy()

        if city_key == "srinagar" and "state" in matching_stays.columns:
            state_names = matching_stays["state"].map(norm)

            matching_stays = matching_stays[
                state_names.isin({
                    "jammu kashmir",
                    "jammu and kashmir",
                })
            ].copy()

        if matching_stays.empty:
            return []

        effective_preferences = list(preferences or [])

        temple_focused_cities = {
            "ujjain",
            "goa",
            "varanasi",
            "haridwar",
            "ayodhya",
            "mathura",
            "vrindavan",
        }

        if norm(city) in temple_focused_cities:
            effective_preferences = [
                preference
                for preference in effective_preferences
                if norm(preference) not in {
                    "mountain view",
                    "mountain views",
                }
            ]

        beach_cities = {
            "goa",
            "puri",
            "varkala",
            "kovalam",
            "gokarna",
            "alleppey",
        }

        if norm(city) not in beach_cities:
            effective_preferences = [
                preference
                for preference in effective_preferences
                if norm(preference) not in {
                    "beach access",
                    "near beach",
                    "beachfront",
                }
            ]

        matching_stays = self._dedupe(matching_stays)

        target_place = self._target_place(
            city,
            purpose,
            attraction,
        )

        context_terms = [
            str(value)
            for value in (travel_context or {}).values()
            if value
        ]

        search_query = " ".join([
            str(purpose or ""),
            str(attraction or ""),
            str(property_type or ""),
            " ".join(effective_preferences),
            " ".join(context_terms),
        ])

        scored_stays = self._score(
            matching_stays,
            search_query,
            effective_preferences,
            property_type,
            target_place,
            radius_km,
        )

        if target_place:
            scored_stays["distance_km"] = scored_stays.apply(
                lambda row: haversine_km(
                    row.get("latitude"),
                    row.get("longitude"),
                    target_place.get("latitude"),
                    target_place.get("longitude"),
                ),
                axis=1,
            )

            search_radius = max(float(radius_km or 1), 0.5)

            nearby_stays = scored_stays[
                scored_stays["distance_km"].notna()
                & (scored_stays["distance_km"] <= search_radius)
            ]

            if not nearby_stays.empty:
                scored_stays = nearby_stays

            scored_stays = scored_stays.sort_values(
                ["recommendation_score", "distance_km"],
                ascending=[False, True],
                na_position="last",
            )

            scored_stays.attrs["target_place"] = target_place

        else:
            scored_stays = scored_stays.sort_values(
                "recommendation_score",
                ascending=False,
            )

        scored_stays = (
            scored_stays
            .head(limit)
            .copy()
            .drop(columns=["_text"], errors="ignore")
        )

        scored_stays = scored_stays.where(
            pd.notna(scored_stays),
            None,
        )

        return scored_stays.to_dict("records")

    def recommend_destinations(
        self,
        property_type=None,
        preferences=None,
        purpose=None,
        limit=10,
        travel_context=None,
        _scored=None,
    ):
        """Rank cities using available stay data and trip preferences."""
        if self.stays.empty:
            return []

        if _scored is not None:
            scored_stays = _scored.copy()
        else:
            scored_stays = self._dedupe(self.stays)

        if "_text" not in scored_stays.columns:
            text_columns = [
                column
                for column in [
                    "property_name",
                    "property_type",
                    "hotel_description",
                    "hotel_facilities",
                    "city",
                    "state",
                    "country",
                ]
                if column in scored_stays.columns
            ]

            scored_stays["_text"] = (
                scored_stays[text_columns]
                .fillna("")
                .astype(str)
                .agg(" ".join, axis=1)
            )

        context = travel_context or {}

        # Keep the property text search separate from broad trip answers.
        # Region names, trip length and companion details should not be
        # treated as hotel description keywords.
        search_query = " ".join([
            str(purpose or ""),
            str(property_type or ""),
            " ".join(preferences or []),
        ]).strip()

        if _scored is None:
            scored_stays = self._score(
                scored_stays,
                search_query,
                preferences or [],
                property_type,
                include_breakdown=False,
            )

        group_columns = [
            column
            for column in ["city", "state", "country"]
            if column in scored_stays.columns
        ]

        grouped_destinations = (
            scored_stays
            .groupby(group_columns, dropna=False)
            .agg(
                match_score=("recommendation_score", "mean"),
                matching_stays=("property_name", "count"),
                score_coverage=("score_coverage", "mean"),
            )
            .reset_index()
        )

        grouped_destinations["city"] = (
            grouped_destinations
            .get(
                "city",
                pd.Series(index=grouped_destinations.index, dtype=object),
            )
            .fillna("")
        )

        grouped_destinations = grouped_destinations[
            grouped_destinations["city"].astype(str).str.strip() != ""
        ].copy()

        # When there are enough cities with three or more properties,
        # prefer that larger inventory group.
        if (grouped_destinations["matching_stays"] >= 3).any():
            grouped_destinations = grouped_destinations[
                grouped_destinations["matching_stays"] >= 3
            ].copy()

        # These groups are simple location categories used for context
        # ranking. They are not external travel or weather predictions.
        north_india = {
            "himachal pradesh",
            "uttarakhand",
            "jammu and kashmir",
            "ladakh",
            "punjab",
            "haryana",
            "delhi",
            "uttar pradesh",
        }

        south_india = {
            "tamil nadu",
            "kerala",
            "karnataka",
            "andhra pradesh",
            "telangana",
        }

        west_india = {
            "goa",
            "maharashtra",
            "gujarat",
            "rajasthan",
        }

        east_and_northeast_india = {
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
            "north india": north_india,
            "south india": south_india,
            "west india": west_india,
            "east and northeast india": east_and_northeast_india,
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

        # These sets provide broad trip-shape hints for the ranking formula.
        # The score is not a route planner or a live weather forecast.
        hill_cities = hill_cities | {
            "nainital",
            "gangtok",
            "dharamshala",
        }

        short_break_cities = heritage_cities | {
            "agra",
            "amritsar",
            "rishikesh",
            "haridwar",
            "jaipur",
            "mathura",
            "vrindavan",
        }

        extended_trip_cities = hill_cities | beach_cities | {
            "kerala",
            "sikkim",
            "ladakh",
        }

        context_scores = []

        for _index, destination in grouped_destinations.iterrows():
            city_key = norm(destination.get("city"))
            state_key = norm(destination.get("state"))

            matching_factors = []

            if region in region_states:
                region_match = (
                    1.0
                    if state_key in region_states[region]
                    else 0.0
                )
                matching_factors.append(region_match)

            if "mountain" in landscape or "hill station" in landscape:
                is_hill_destination = (
                    city_key in hill_cities
                    or state_key in {
                        "himachal pradesh",
                        "uttarakhand",
                        "sikkim",
                        "jammu and kashmir",
                        "ladakh",
                    }
                )
                matching_factors.append(
                    1.0 if is_hill_destination else 0.15
                )

            elif "beach" in landscape or "coastline" in landscape:
                is_beach_destination = (
                    city_key in beach_cities
                    or state_key in {"goa", "kerala", "odisha"}
                )
                matching_factors.append(
                    1.0 if is_beach_destination else 0.15
                )

            elif "historic" in landscape or "temple" in landscape:
                matching_factors.append(
                    1.0 if city_key in heritage_cities else 0.35
                )

            elif (
                "forest" in landscape
                or "lake" in landscape
                or "greenery" in landscape
            ):
                matching_factors.append(
                    0.85 if city_key in hill_cities else 0.45
                )

            if "cool weather" in climate:
                is_cool_destination = (
                    city_key in hill_cities
                    or state_key in {
                        "himachal pradesh",
                        "uttarakhand",
                        "sikkim",
                        "jammu and kashmir",
                    }
                )
                matching_factors.append(
                    1.0 if is_cool_destination else 0.2
                )

            elif "warm and sunny" in climate:
                is_warm_destination = (
                    city_key in beach_cities
                    or state_key in {"goa", "kerala", "rajasthan"}
                )
                matching_factors.append(
                    0.9 if is_warm_destination else 0.5
                )

            # The purpose can add a destination-level signal even when the
            # user did not choose a landscape.
            if any(
                word in purpose_key
                for word in ("beach", "coast", "nightlife")
            ):
                purpose_match = (
                    1.0
                    if city_key in beach_cities
                    or state_key in {"goa", "kerala", "odisha"}
                    else 0.2
                )
                matching_factors.append(purpose_match)

            elif any(
                word in purpose_key
                for word in ("temple", "heritage", "culture", "sightseeing")
            ):
                matching_factors.append(
                    1.0 if city_key in heritage_cities else 0.45
                )

            elif any(
                word in purpose_key
                for word in ("adventure", "outdoors", "nature", "mountain")
            ):
                is_outdoor_destination = (
                    city_key in hill_cities
                    or state_key in {
                        "himachal pradesh",
                        "uttarakhand",
                        "sikkim",
                        "ladakh",
                    }
                )
                matching_factors.append(
                    1.0 if is_outdoor_destination else 0.45
                )

            elif "romantic" in purpose_key:
                is_romantic_destination = (
                    city_key in hill_cities
                    or city_key in beach_cities
                )
                matching_factors.append(
                    0.85 if is_romantic_destination else 0.55
                )

            # Family trips receive a broad preference for destinations with
            # a mix of established sightseeing and stay options.
            if "family" in companions:
                family_friendly = (
                    city_key in heritage_cities
                    or city_key in beach_cities
                    or city_key in hill_cities
                )
                matching_factors.append(
                    0.85 if family_friendly else 0.55
                )

            if "packed" in pace:
                matching_factors.append(
                    0.8
                    if city_key in heritage_cities or city_key in beach_cities
                    else 0.6
                )

            elif "slow" in pace:
                matching_factors.append(
                    0.85
                    if city_key in hill_cities or city_key in beach_cities
                    else 0.6
                )

            # Duration is treated as a broad trip-shape preference.
            # Roamly does not calculate journey times or claim a city can be
            # completed within a fixed number of days.
            if duration:
                if "weekend" in duration or "1 2 nights" in duration:
                    matching_factors.append(
                        0.9 if city_key in short_break_cities else 0.65
                    )

                elif "3 4 days" in duration:
                    is_short_trip = (
                        city_key in short_break_cities
                        or city_key in hill_cities
                        or city_key in beach_cities
                    )
                    matching_factors.append(
                        0.9 if is_short_trip else 0.7
                    )

                elif any(
                    period in duration
                    for period in (
                        "5 7 days",
                        "8 10 days",
                        "more than 10 days",
                    )
                ):
                    matching_factors.append(
                        0.9
                        if city_key in extended_trip_cities
                        else 0.65
                    )

            # The interface asks for a quarter, not exact travel dates.
            # These are light ranking hints, not live weather information.
            if travel_month and travel_month != "dates are flexible":
                if travel_month == "october december":
                    if (
                        city_key in heritage_cities
                        or city_key in beach_cities
                    ):
                        season_score = 0.9
                    elif city_key in hill_cities:
                        season_score = 0.8
                    else:
                        season_score = 0.65

                elif travel_month == "january march":
                    if (
                        city_key in heritage_cities
                        or city_key in beach_cities
                    ):
                        season_score = 0.9
                    elif city_key in hill_cities:
                        season_score = 0.75
                    else:
                        season_score = 0.65

                elif travel_month == "april june":
                    if city_key in hill_cities:
                        season_score = 0.95
                    elif city_key in heritage_cities:
                        season_score = 0.65
                    else:
                        season_score = 0.7

                else:
                    # July to September: do not claim that places are
                    # guaranteed to be safe from monsoon conditions.
                    season_score = (
                        0.7 if city_key in hill_cities else 0.6
                    )

                matching_factors.append(season_score)

            if matching_factors:
                context_scores.append(
                    sum(matching_factors) / len(matching_factors)
                )
            else:
                context_scores.append(None)

        grouped_destinations["context_match"] = context_scores

        has_context_scores = any(
            score is not None
            for score in context_scores
        )

        if has_context_scores:
            grouped_destinations["base_match_score"] = (
                grouped_destinations["match_score"]
            )

            # The original engine gives 75% weight to stay data and 25%
            # weight to the traveller's broader context.
            grouped_destinations["match_score"] = grouped_destinations.apply(
                lambda row: (
                    0.75 * float(row["match_score"])
                    + 0.25 * (
                        float(row["context_match"])
                        if pd.notna(row["context_match"])
                        else 0.5
                    )
                ),
                axis=1,
            )

        ranked_destinations = grouped_destinations.sort_values(
            ["match_score", "matching_stays"],
            ascending=[False, False],
        ).head(limit)

        ranked_destinations = ranked_destinations.where(
            pd.notna(ranked_destinations),
            None,
        )

        return ranked_destinations.to_dict("records")

    def recommend_complete_trip(
        self,
        property_type=None,
        preferences=None,
        purpose=None,
        limit=5,
        travel_context=None,
    ):
        """Return destination ideas together with matching stays."""
        effective_preferences = list(preferences or [])

        search_query = " ".join([
            str(purpose or ""),
            str(property_type or ""),
            " ".join(effective_preferences),
        ]).strip()

        # Calculate the stay scores once. The same results are then reused
        # to rank destinations and select example stays for each destination.
        ranked_stays = self._score(
            self._dedupe(self.stays),
            search_query,
            effective_preferences,
            property_type,
            include_breakdown=False,
        )

        destinations = self.recommend_destinations(
            property_type,
            preferences,
            purpose,
            limit,
            travel_context,
            _scored=ranked_stays,
        )

        if not destinations:
            return []

        results = []

        for destination in destinations:
            city_key = norm(destination.get("city"))
            state_key = norm(destination.get("state"))

            city_values = ranked_stays["city"].fillna("").map(norm)

            state_values = (
                ranked_stays
                .get(
                    "state",
                    pd.Series("", index=ranked_stays.index),
                )
                .fillna("")
                .map(norm)
            )

            destination_stays = ranked_stays[
                city_values.eq(city_key)
                & state_values.eq(state_key)
            ].head(3).copy()

            destination_stays = destination_stays.drop(
                columns=["_text", "_row_idx"],
                errors="ignore",
            )

            destination_stays = destination_stays.where(
                pd.notna(destination_stays),
                None,
            )

            results.append({
                "destination": destination,
                "recommended_stays": destination_stays.to_dict("records"),
            })

        return results
