"""Roamly recommendation engine with explainable weighted-fit scoring."""
from __future__ import annotations
import math, re, sqlite3, unicodedata
from pathlib import Path
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "travel_stay.db"
AMENITY_COLUMNS = {
    "wifi": "has_wifi", "wi fi": "has_wifi", "wi-fi": "has_wifi", "parking": "has_parking",
    "restaurant": "has_restaurant", "pool": "has_pool", "swimming pool": "has_pool",
    "air conditioning": "has_air_conditioning", "ac": "has_air_conditioning"
}
# Weights sum to 100. A factor is only counted when the request asks for it and
# the individual property has enough data to evaluate it.
WEIGHTS = {"location":30, "preference":25, "property_type":15, "rating":15, "amenities":10, "review_confidence":5}

def norm(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).casefold()
    return re.sub(r"[^a-z0-9]+", " ", value).strip()

def haversine_km(lat1, lon1, lat2, lon2):
    if any(pd.isna(x) for x in (lat1, lon1, lat2, lon2)): return None
    r = 6371.0088
    p1, p2 = math.radians(float(lat1)), math.radians(float(lat2))
    dp, dl = math.radians(float(lat2)-float(lat1)), math.radians(float(lon2)-float(lon1))
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(a))

class TravelRecommendationEngine:
    def __init__(self, db_path=DB_PATH):
        self.db_path = Path(db_path)
        self.semantic_model = None
        self.semantic_error = None
        self.reload()

    def reload(self):
        self.semantic_model = None
        self.semantic_error = None
        with sqlite3.connect(self.db_path) as con:
            self.stays = pd.read_sql_query("SELECT * FROM stays", con)
            self.destinations = pd.read_sql_query("SELECT * FROM destinations", con)
            try: self.places = pd.read_sql_query("SELECT * FROM places", con)
            except Exception: self.places = pd.DataFrame()
        if self.stays.empty:
            self.vectorizer, self.matrix = None, None
            return
        text_cols = [c for c in ["property_name","property_type","hotel_brand","hotel_description","hotel_facilities","room_type","city","address"] if c in self.stays]
        self.stays["_text"] = self.stays[text_cols].fillna("").astype(str).agg(" ".join, axis=1)
        self.vectorizer = TfidfVectorizer(stop_words="english", max_features=12000, ngram_range=(1,2), min_df=1)
        self.matrix = self.vectorizer.fit_transform(self.stays["_text"].tolist())

    def _dedupe(self, df):
        if df.empty: return df
        d=df.copy()
        d["_property_key"] = d.apply(lambda r: "|".join((norm(r.get("property_name")),norm(r.get("city")))),axis=1)
        rating=pd.to_numeric(d.get("review_rating"),errors="coerce").fillna(0)
        reviews=pd.to_numeric(d.get("review_count"),errors="coerce").fillna(0).clip(upper=10000)
        d["_quality"]=rating*100+reviews/100
        # Prefer the row with the strongest verified property metadata and image.
        d["_quality"] += d.get("image_url",pd.Series(index=d.index,dtype=object)).fillna("").astype(str).str.startswith(("http://","https://")).astype(int)*1000
        return d.sort_values("_quality",ascending=False).drop_duplicates("_property_key").drop(columns=["_property_key","_quality"],errors="ignore")

    def _target_place(self, city, purpose=None, attraction=None):
        if self.places.empty: return None
        p=self.places[self.places["city"].map(norm)==norm(city)].copy()
        if p.empty:return None
        query=norm(attraction or "")
        if query and query not in {"no specific attraction","no specific area"}:
            exact=p[p["name"].map(norm).str.contains(re.escape(query),na=False)]
            if not exact.empty:return exact.iloc[0].to_dict()
            # match a key phrase in the user's selected attraction
            words=[w for w in query.split() if len(w)>3]
            if words:
                scored=p["name"].map(lambda n:sum(w in norm(n) for w in words))
                if scored.max()>0:return p.loc[scored.idxmax()].to_dict()
        if norm(city)=="ujjain":
            temple=p[p["name"].map(norm).str.contains("mahakaleshwar",na=False)]
            if not temple.empty:return temple.iloc[0].to_dict()
        if norm(city)=="goa" and (not attraction or "beach" in norm(attraction)):
            beaches=p[p["category"].map(norm).str.contains("beach",na=False)]
            if not beaches.empty:return beaches.iloc[0].to_dict()
        if purpose and norm(purpose) in {"temple darshan","religious visit","pilgrimage","mahakaleshwar darshan","other temple visits"}:
            temple=p[p["category"].map(norm).str.contains("temple|religious|worship",na=False)]
            if not temple.empty:return temple.iloc[0].to_dict()
        return None

    def _semantic_similarity(self, query, texts):
        """Return semantic similarities in [0, 1], or None when optional ML is unavailable."""
        if not query or not texts:
            return None
        try:
            if self.semantic_model is None:
                from sentence_transformers import SentenceTransformer
                self.semantic_model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
            q_emb = self.semantic_model.encode([query], normalize_embeddings=True, convert_to_numpy=True)
            t_emb = self.semantic_model.encode(texts, normalize_embeddings=True, convert_to_numpy=True, show_progress_bar=False)
            # Cosine values can be negative; map to [0, 1] for consistent score blending.
            sims = (t_emb @ q_emb[0] + 1.0) / 2.0
            return sims.clip(0.0, 1.0)
        except Exception as exc:
            # Keep Roamly fully usable offline or without the optional model installed.
            self.semantic_error = str(exc)
            return None

    def _score(self, df, query, preferences, property_type, target=None, radius_km=1):
        if df.empty:
            return df
        d = df.copy()
        texts = d["_text"].fillna("").astype(str).tolist()
        tfidf_sims = [0.0] * len(d)
        if self.vectorizer is not None and query.strip():
            qv = self.vectorizer.transform([query])
            tfidf_sims = cosine_similarity(qv, self.vectorizer.transform(texts)).ravel()
        semantic_sims = self._semantic_similarity(query, texts) if query.strip() else None
        pref_amenities = [(p, AMENITY_COLUMNS[norm(p)]) for p in (preferences or []) if norm(p) in AMENITY_COLUMNS]
        scores, coverages, breakdowns = [], [], []
        labels = {
            "location": "Location and proximity", "preference": "Semantic preference match",
            "property_type": "Property type", "rating": "Guest rating",
            "amenities": "Requested amenities", "review_confidence": "Review confidence"
        }
        for pos, (_, row) in enumerate(d.iterrows()):
            factors = {}
            if target and all(pd.notna(target.get(k)) for k in ("latitude", "longitude")) and pd.notna(row.get("latitude")) and pd.notna(row.get("longitude")):
                dist = haversine_km(row.get("latitude"), row.get("longitude"), target.get("latitude"), target.get("longitude"))
                if dist is not None:
                    radius = max(float(radius_km or 1), 0.5)
                    factors["location"] = (max(0.0, 1.0 - dist / radius), WEIGHTS["location"])
            if query.strip() and str(row.get("_text") or "").strip():
                tfidf_value = float(tfidf_sims[pos] or 0.0)
                if semantic_sims is not None:
                    semantic_value = float(semantic_sims[pos])
                    pref_value = 0.25 * tfidf_value + 0.75 * semantic_value
                else:
                    pref_value = tfidf_value
                factors["preference"] = (max(0.0, min(1.0, pref_value)), WEIGHTS["preference"])
            if property_type and pd.notna(row.get("property_type")) and str(row.get("property_type")).strip():
                wanted, actual = norm(property_type), norm(row.get("property_type"))
                factors["property_type"] = (1.0 if wanted in actual or actual in wanted else 0.0, WEIGHTS["property_type"])
            rating = pd.to_numeric(pd.Series([row.get("review_rating")]), errors="coerce").iloc[0]
            if pd.notna(rating):
                # Most source ratings are on a 0-10 scale; preserve that scale.
                rating_value = max(0.0, min(10.0, float(rating))) / 10.0
                factors["rating"] = (rating_value, WEIGHTS["rating"])
            known = []
            for _, col in pref_amenities:
                value = row.get(col)
                if pd.notna(value):
                    known.append(1.0 if str(value).strip().lower() in {"1", "1.0", "true", "yes"} else 0.0)
            if known:
                factors["amenities"] = (sum(known) / len(known), WEIGHTS["amenities"])
            reviews = pd.to_numeric(pd.Series([row.get("review_count")]), errors="coerce").iloc[0]
            if pd.notna(reviews):
                confidence = min(1.0, math.log1p(max(0.0, float(reviews))) / math.log1p(500))
                factors["review_confidence"] = (confidence, WEIGHTS["review_confidence"])

            available_weight = sum(weight for _, weight in factors.values())
            score = sum(value * weight for value, weight in factors.values()) / available_weight if available_weight else 0.0
            breakdown = {}
            for key, (value, weight) in factors.items():
                breakdown[key] = {
                    "label": labels[key], "value": round(value, 4), "weight": weight,
                    "contribution": round((value * weight / available_weight) * 100, 2) if available_weight else 0,
                    "raw_points": round(value * weight, 2)
                }
            scores.append(score)
            coverages.append(available_weight / 100.0)
            breakdowns.append({
                "factors": breakdown,
                "available_weight": available_weight,
                "missing_weight": 100 - available_weight,
                "coverage": round(available_weight / 100.0, 4),
                "method": "Sentence Transformer + TF-IDF" if semantic_sims is not None else "TF-IDF fallback",
                "formula": "Final score = sum(factor score × factor weight) / sum(available factor weights)"
            })
        d["recommendation_score"] = scores
        d["score_coverage"] = coverages
        d["score_breakdown"] = breakdowns
        return d.sort_values("recommendation_score", ascending=False)

    def recommend_stays(self, city, property_type=None, preferences=None, purpose=None, attraction=None, radius_km=1, limit=10, travel_context=None):
        d=self.stays[self.stays["city"].map(norm)==norm(city)].copy()
        if d.empty:return []
        effective=list(preferences or [])
        if norm(city) in {"ujjain","goa","varanasi","haridwar","ayodhya","mathura","vrindavan"}:
            effective=[p for p in effective if norm(p) not in {"mountain view","mountain views"}]
        if norm(city) not in {"goa","puri","varkala","kovalam","gokarna","alleppey"}:
            effective=[p for p in effective if norm(p) not in {"beach access","near beach","beachfront"}]
        d=self._dedupe(d)
        target=self._target_place(city,purpose,attraction)
        context_terms = [str(v) for v in (travel_context or {}).values() if v]
        query=" ".join([str(purpose or ""),str(attraction or ""),str(property_type or "")," ".join(effective)," ".join(context_terms)])
        d=self._score(d,query,effective,property_type,target,radius_km)
        if target:
            d["distance_km"]=d.apply(lambda r:haversine_km(r.get("latitude"),r.get("longitude"),target.get("latitude"),target.get("longitude")),axis=1)
            radius=max(float(radius_km or 1),0.5)
            inside=d[d["distance_km"].notna() & (d["distance_km"]<=radius)]
            if not inside.empty:d=inside
            d=d.sort_values(["recommendation_score","distance_km"],ascending=[False,True],na_position="last")
            d.attrs["target_place"]=target
        else:d=d.sort_values("recommendation_score",ascending=False)
        d=d.head(limit).copy().drop(columns=["_text"],errors="ignore")
        d=d.where(pd.notna(d),None)
        return d.to_dict("records")

    def recommend_destinations(self, property_type=None, preferences=None, purpose=None, limit=10, travel_context=None):
        """Rank destinations from available stay evidence plus the traveller's context."""
        if self.stays.empty:
            return []
        d = self._dedupe(self.stays)
        # Unmapped source rows can be individual properties in small localities, not
        # reliable destination recommendations. Exclude them from destination discovery.
        if "destination_id" in d.columns:
            d = d[d["destination_id"].notna()].copy()
        if d.empty:
            return []
        if "_text" not in d:
            text_cols = [c for c in ["property_name", "property_type", "hotel_description", "hotel_facilities", "city", "state", "country"] if c in d]
            d["_text"] = d[text_cols].fillna("").astype(str).agg(" ".join, axis=1)
        context = travel_context or {}
        # Keep hotel-text relevance separate from broad trip-planning answers.
        # Words such as "North India", "3-4 days" and "family" are not hotel
        # description keywords and previously diluted TF-IDF similarity.
        query = " ".join([str(purpose or ""), str(property_type or ""), " ".join(preferences or [])]).strip()
        d = self._score(d, query, preferences or [], property_type)
        # Prefer a real destination_id, but retain valid city/state rows when source mapping is missing.
        group_cols = [c for c in ["city", "state", "country"] if c in d.columns]
        grouped = d.groupby(group_cols, dropna=False).agg(
            match_score=("recommendation_score", "mean"),
            matching_stays=("property_name", "nunique"),
            score_coverage=("score_coverage", "mean")
        ).reset_index()
        grouped["city"] = grouped.get("city", pd.Series(index=grouped.index, dtype=object)).fillna("")
        grouped = grouped[grouped["city"].astype(str).str.strip() != ""].copy()
        # Lightweight geographic/context reranking makes the two discovery modes useful
        # even before Roamly has enough user-feedback data to train a learned ranker.
        context_scores = []
        north = {"himachal pradesh", "uttarakhand", "jammu and kashmir", "ladakh", "punjab", "haryana", "delhi", "uttar pradesh"}
        south = {"tamil nadu", "kerala", "karnataka", "andhra pradesh", "telangana"}
        west = {"goa", "maharashtra", "gujarat", "rajasthan"}
        east = {"west bengal", "odisha", "bihar", "jharkhand", "assam", "meghalaya", "sikkim", "arunachal pradesh", "nagaland", "manipur", "mizoram", "tripura"}
        region_states = {"north india": north, "south india": south, "west india": west, "east and northeast india": east}
        hill_cities = {"manali", "shimla", "ooty", "mussoorie", "srinagar", "darjeeling", "munnar", "gangtok", "nainital", "dharamshala"}
        beach_cities = {"goa", "puri", "varkala", "kovalam", "gokarna", "alleppey", "pondicherry", "digha"}
        heritage_cities = {"ujjain", "varanasi", "jaipur", "agra", "ayodhya", "mathura", "vrindavan", "amritsar", "khajuraho"}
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
        short_break_cities = heritage_cities | {"agra", "amritsar", "rishikesh", "haridwar", "jaipur", "mathura", "vrindavan"}
        extended_trip_cities = hill_cities | beach_cities | {"kerala", "sikkim", "ladakh"}
        for _, row in grouped.iterrows():
            city_key, state_key = norm(row.get("city")), norm(row.get("state"))
            parts = []
            if region in region_states:
                parts.append(1.0 if state_key in region_states[region] else 0.0)
            if "mountain" in landscape or "hill station" in landscape:
                parts.append(1.0 if city_key in hill_cities or state_key in {"himachal pradesh", "uttarakhand", "sikkim", "jammu and kashmir", "ladakh"} else 0.15)
            elif "beach" in landscape or "coastline" in landscape:
                parts.append(1.0 if city_key in beach_cities or state_key in {"goa", "kerala", "odisha"} else 0.15)
            elif "historic" in landscape or "temple" in landscape:
                parts.append(1.0 if city_key in heritage_cities else 0.35)
            elif "forest" in landscape or "lake" in landscape or "greenery" in landscape:
                parts.append(0.85 if city_key in hill_cities else 0.45)
            if "cool weather" in climate:
                parts.append(1.0 if city_key in hill_cities or state_key in {"himachal pradesh", "uttarakhand", "sikkim", "jammu and kashmir"} else 0.2)
            elif "warm and sunny" in climate:
                parts.append(0.9 if city_key in beach_cities or state_key in {"goa", "kerala", "rajasthan"} else 0.5)
            # Purpose adds a destination-level signal even when the traveller
            # did not explicitly choose a landscape.
            if any(x in purpose_key for x in ("beach", "coast", "nightlife")):
                parts.append(1.0 if city_key in beach_cities or state_key in {"goa", "kerala", "odisha"} else 0.2)
            elif any(x in purpose_key for x in ("temple", "heritage", "culture", "sightseeing")):
                parts.append(1.0 if city_key in heritage_cities else 0.45)
            elif any(x in purpose_key for x in ("adventure", "outdoors", "nature", "mountain")):
                parts.append(1.0 if city_key in hill_cities or state_key in {"himachal pradesh", "uttarakhand", "sikkim", "ladakh"} else 0.45)
            elif "romantic" in purpose_key:
                parts.append(0.85 if city_key in hill_cities or city_key in beach_cities else 0.55)
            # A slower trip benefits from destinations with a meaningful
            # stay inventory; fast-paced trips are less restrictive.
            if "family" in companions:
                parts.append(0.85 if city_key in heritage_cities or city_key in beach_cities or city_key in hill_cities else 0.55)
            if "packed" in pace:
                parts.append(0.8 if city_key in heritage_cities or city_key in beach_cities else 0.6)
            elif "slow" in pace:
                parts.append(0.85 if city_key in hill_cities or city_key in beach_cities else 0.6)
            # Duration is considered only as a broad trip-shape preference.
            # We do not infer travel times or claim a destination can be "completed" in X days.
            if duration:
                if "weekend" in duration or "1 2 nights" in duration:
                    parts.append(0.9 if city_key in short_break_cities else 0.65)
                elif "3 4 days" in duration:
                    parts.append(0.9 if city_key in short_break_cities or city_key in hill_cities or city_key in beach_cities else 0.7)
                elif any(x in duration for x in ("5 7 days", "8 10 days", "more than 10 days")):
                    parts.append(0.9 if city_key in extended_trip_cities else 0.65)
            # Quarter-level season fit is a light prior, because the UI asks for
            # a quarter rather than exact dates and no live weather feed is connected.
            if travel_month and travel_month != "dates are flexible":
                if travel_month == "october december":
                    season_score = 0.9 if city_key in heritage_cities or city_key in beach_cities else (0.8 if city_key in hill_cities else 0.65)
                elif travel_month == "january march":
                    season_score = 0.9 if city_key in heritage_cities or city_key in beach_cities else (0.75 if city_key in hill_cities else 0.65)
                elif travel_month == "april june":
                    season_score = 0.95 if city_key in hill_cities else (0.65 if city_key in heritage_cities else 0.7)
                else:  # July-September: avoid claiming monsoon-safe conditions.
                    season_score = 0.7 if city_key in hill_cities else 0.6
                parts.append(season_score)
            context_scores.append(sum(parts) / len(parts) if parts else None)
        grouped["context_match"] = context_scores
        has_context = any(v is not None for v in context_scores)
        if has_context:
            grouped["base_match_score"] = grouped["match_score"]
            grouped["match_score"] = grouped.apply(lambda r: 0.75 * float(r["match_score"]) + 0.25 * (float(r["context_match"]) if pd.notna(r["context_match"]) else 0.5), axis=1)
        out = grouped.sort_values(["match_score", "matching_stays"], ascending=[False, False]).head(limit)
        return out.where(pd.notna(out), None).to_dict("records")

    def recommend_complete_trip(self, property_type=None, preferences=None, purpose=None, limit=5, travel_context=None):
        destinations = self.recommend_destinations(property_type, preferences, purpose, limit, travel_context)
        results = []
        for dest in destinations:
            stays = self.recommend_stays(dest.get("city"), property_type, preferences, purpose=purpose, limit=3, travel_context=travel_context)
            results.append({"destination": dest, "recommended_stays": stays})
        return results
