# Roamly: Travel and Stay Assistant (V16)

Roamly is a Flask web application that helps a user explore Indian destinations and accommodation options. It uses a local SQLite database, a recommendation engine and OpenStreetMap data for nearby places.

V16 is a student-friendly code refactor based on the V15 project. The purpose of this version is to make the source easier to read, explain and maintain while keeping the existing features and user interface.

## What Roamly can do

The planner has three recommendation modes:

1. **Destination to Stay:** Choose a city and receive accommodation matches.
2. **Stay Preference to Destination:** Choose the type of experience you want and discover destinations.
3. **Complete Trip:** View destination ideas together with a shortlist of suggested stays.

The application also includes account sign-up and login, adaptive follow-up questions, destination and landmark suggestions, recommendation score explanations, a map, stay details and a light/dark theme.

## Technology used

- Python and Flask for the web application.
- SQLite for users, destinations, stays and nearby places.
- Pandas and NumPy for data handling and score calculations.
- Scikit-learn TF-IDF and cosine similarity for text matching.
- HTML, CSS and JavaScript for the frontend.
- OpenStreetMap, Nominatim and Overpass for map and place data.

Sentence Transformers are optional. The normal recommendation flow uses TF-IDF and does not require the optional model.

## Project structure

```text
Travel_Stay_Project/
├── app.py
├── recommendation_engine.py
├── travel_stay.db
├── requirements.txt
├── requirements-ml.txt
├── START_ROAMLY.bat
├── services/
│   └── osm_service.py
├── scripts/
│   ├── preprocess.py
│   ├── import_stays.py
│   └── repair_database.py
├── templates/
│   ├── index.html
│   ├── results.html
│   ├── signup.html
│   └── stay_details.html
├── static/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   ├── app.js
│   │   ├── results.js
│   │   ├── stay-details.js
│   │   └── journey-theme.js
│   └── images/
└── data/
    ├── raw/
    ├── processed/
    └── osm_cache/
```

The image, CSV and database files are project assets/data. They are not rewritten during a source-code formatting refactor.

## Run on Windows

Open PowerShell in the project folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Then open [http://127.0.0.1:5000](http://127.0.0.1:5000).

You can also double-click `START_ROAMLY.bat`. The launcher creates the virtual environment when it is missing, installs the main dependencies if needed and starts the Flask server.

## How the recommendation score works

The stay recommendation score uses weighted factors:

| Factor | Weight |
| --- | ---: |
| Location and proximity | 30% |
| Text preference match | 25% |
| Property type | 15% |
| Guest rating | 15% |
| Requested amenities | 10% |
| Review confidence | 5% |

The total score is calculated using the factors that have enough data for that property:

```text
Final score =
    Sum(factor score * factor weight)
    / Sum(available factor weights)
```

This missing-data adjustment means a property is not automatically treated as a zero when a field is absent. The score breakdown shows which factors contributed and how much of the original weight was available.

For destination discovery, the engine groups stay matches by city, state and country. When a user provides trip-context answers, the destination score combines the stay-data score with a context score. The current balance is 75% stay-data score and 25% trip-context score.

These are ranking scores, not probabilities of satisfaction.

## Database and data notes

- The supplied stay catalogue comes from a historical accommodation sample, with a crawl date in 2016.
- The source data does not provide reliable current nightly prices.
- Roamly does not show live hotel availability and does not make bookings.
- OpenStreetMap data is community maintained and its coverage varies by city.
- Distances to selected landmarks are straight-line estimates, not driving or walking distances.
- Fallback accommodation images are illustrative. A property-specific image URL is used only when the data contains one.

The repository does not track the SQLite database file. Before running Roamly, copy your existing V15 `travel_stay.db` into the project root. Keep a backup of that file and do not replace it with an empty database.

Do not delete or rebuild `travel_stay.db` as part of normal startup.

## Adding accommodation records

Put a new CSV file inside `data/raw/`. The minimum fields are `property_name` (or `name`) and `city`.

Example:

```powershell
.\.venv\Scripts\python.exe scripts/import_stays.py data/raw/new_stays.csv
```

The importer checks for duplicate properties and maps a stay only when the location match is sufficiently clear. Ambiguous or unresolved city records are retained without an invented destination match.

After importing, restart Flask so the in-memory recommendation engine reloads the database.

## Data preparation and maintenance scripts

- `scripts/preprocess.py` cleans the original sample and writes a separate preprocessed database. It does not overwrite the live application database.
- `scripts/import_stays.py` adds new accommodation records incrementally.
- `scripts/repair_database.py` creates a backup before making database repairs. It is a maintenance script, not part of normal startup.

Run maintenance scripts only when you understand the changes they make and have a backup.

## Optional semantic matching

To enable the Sentence Transformer option:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

Then set the environment variable:

```powershell
$env:ROAMLY_ENABLE_SEMANTIC="1"
```

The first use downloads the `all-MiniLM-L6-v2` model. If the model cannot be loaded, Roamly falls back to TF-IDF.

## Useful files to explain in a project viva

- `app.py`: Flask routes, login/signup, validation and API responses.
- `recommendation_engine.py`: text matching, weighted scoring, destination ranking and complete-trip results.
- `services/osm_service.py`: fetching and saving nearby OpenStreetMap places.
- `static/js/app.js`: planner interactions, follow-up questions, API calls and map display.
- `static/js/results.js`: building recommendation cards on the results page.
- `static/js/stay-details.js`: displaying the selected stay or trip details.
- `scripts/preprocess.py`: cleaning the original accommodation dataset.
- `scripts/import_stays.py`: safely adding more stay records.

## Local prototype security

The sign-up flow stores password hashes, not plain-text passwords. Email verification, password recovery, CSRF protection, rate limiting and production account security are not configured. Set a strong `ROAMLY_SECRET_KEY` before using the application outside a local development environment.
