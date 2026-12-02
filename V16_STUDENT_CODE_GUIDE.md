# Roamly V16: Student Code Guide

This guide explains the main files and the basic flow of the application in simple terms.

## 1. What happens when the user opens Roamly?

1. The browser requests the home page.
2. Flask checks whether the user is logged in.
3. Flask loads the HTML template from the `templates` folder.
4. The browser loads the CSS and JavaScript from the `static` folder.
5. JavaScript listens for actions such as selecting a mode, typing a city and submitting the form.

The main Flask file is `app.py`. It connects the pages to the database and recommendation engine.

## 2. What are the three modes?

**Destination to Stay**

The user selects a city. Roamly asks follow-up questions, then finds accommodation records for that city. If a nearby landmark is selected, the engine calculates straight-line distance from the landmark to each stay.

**Stay Preference to Destination**

The user describes the kind of trip they want, such as a beach holiday or a mountain trip. Roamly groups accommodation records by city and ranks the destinations.

**Complete Trip**

Roamly ranks destinations and returns a small list of stays for each suggested destination.

## 3. How does Flask communicate with JavaScript?

JavaScript sends HTTP requests to Flask API routes.

Examples:

| Route | Purpose |
| --- | --- |
| `/api/signup` | Create a user account |
| `/api/login` | Check login details |
| `/api/destinations` | Search destination names |
| `/api/questions` | Get follow-up questions |
| `/api/places/search` | Search nearby places |
| `/api/recommend` | Generate recommendations |
| `/api/osm/import-city` | Import map data for a city |
| `/api/health` | Check basic database counts |

A JSON request is used so JavaScript can send the user's selected options. Flask returns JSON containing the result records and status.

## 4. How does TF-IDF help?

TF-IDF stands for Term Frequency-Inverse Document Frequency.

- Term Frequency measures how often a word appears in one property's text.
- Inverse Document Frequency gives less importance to words that appear in almost every record.
- The result is a numerical vector for each property's text.
- Cosine similarity compares the user's query vector with property vectors.

In Roamly, the text can include a property's name, type, description, facilities, city and address.

## 5. How is the match score calculated?

Roamly uses a weighted average.

```text
Final score =
    Sum(factor score * factor weight)
    ---------------------------------
         Sum(available factor weights)
```

The weights are:

| Factor | Weight |
| --- | ---: |
| Location | 30 |
| Preference text match | 25 |
| Property type | 15 |
| Guest rating | 15 |
| Amenities | 10 |
| Review confidence | 5 |

A factor is included only when enough information is available. For example, if a property's coordinates are missing, its location factor is not included. The remaining available weights are rescaled in the final average.

## 6. How is distance calculated?

The engine uses the Haversine formula. It uses the latitude and longitude of two points and estimates the distance along the Earth's surface.

It is a straight-line distance. It does not calculate road routes, traffic or walking time.

## 7. What does the OpenStreetMap service do?

The file `services/osm_service.py`:

1. Looks up a known city centre or gets coordinates from Nominatim.
2. Sends a query to the Overpass API.
3. Saves the response in a local cache.
4. Reads named places and their coordinates.
5. Saves places in the SQLite `places` table.
6. Adds accommodation records when OSM tags identify a hotel, hostel, guest house or similar property type.

The cache helps avoid downloading the same city data repeatedly.

## 8. Important files

| File | Responsibility |
| --- | --- |
| `app.py` | Flask pages, login, API routes and startup |
| `recommendation_engine.py` | Text matching, scoring and ranking |
| `services/osm_service.py` | OpenStreetMap data import |
| `static/js/app.js` | Planner interactions and API requests |
| `static/js/results.js` | Secondary results page |
| `static/js/stay-details.js` | Detailed stay and destination pages |
| `static/js/journey-theme.js` | Theme button |
| `static/css/style.css` | Website styles |
| `templates/` | HTML pages |
| `scripts/preprocess.py` | Prepare the original sample dataset |
| `scripts/import_stays.py` | Add new stay records safely |
| `scripts/repair_database.py` | Back up and repair database mappings |

## 9. Viva points to remember

- Flask is the backend framework. It handles routes and returns HTML or JSON.
- SQLite stores users, destinations, stays and nearby places.
- pandas is used to work with tabular stay data.
- TF-IDF converts text into numerical vectors.
- Cosine similarity compares text vectors.
- The Haversine formula estimates straight-line distance.
- The recommendation score is a weighted fit score, not a probability.
- Missing data is excluded from the weighted average instead of automatically receiving a zero.
- OpenStreetMap provides place data, but the application does not provide live hotel availability or nightly prices.
