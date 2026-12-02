# Roamly V16

Roamly is a Flask-based travel and accommodation recommendation project. It helps a user explore destinations, find stays near a selected place, and plan a complete trip using preferences such as travel purpose, destination type, region and companions.

This V16 version focuses on making the source code easier for a student to read, understand and explain during a project viva. The recommendation approach, Flask routes, database fields, page behaviour and V15 design are kept the same.

## Main features

- Three recommendation modes:
  1. **Destination to Stay:** choose a destination and find accommodation matches.
  2. **Stay Preference to Destination:** describe the kind of stay or trip you want and discover destinations.
  3. **Complete Trip:** get destination ideas with a shortlist of matching stays.
- Sign-up and login using password hashes.
- Adaptive follow-up questions for destinations such as Ujjain, Goa and Ooty.
- Destination and nearby-place suggestions.
- OpenStreetMap support for nearby places and accommodation records.
- Explainable weighted recommendation scores.
- Light and dark themes.
- Responsive pages for the planner, results and stay details.
- Destination fallback images and property-specific images when the database has them.

## Technology used

| Part | Technology |
| --- | --- |
| Backend | Python and Flask |
| Database | SQLite |
| Data handling | pandas and NumPy |
| Text matching | TF-IDF and cosine similarity from scikit-learn |
| Frontend | HTML, CSS and JavaScript |
| Nearby places | OpenStreetMap, Nominatim and Overpass |

## Project structure

```text
Travel_Stay_Project/
│
├── app.py
├── recommendation_engine.py
├── travel_stay.db              # Keep your existing V15 database here
├── requirements.txt
├── requirements-ml.txt         # Optional semantic-search package
├── START_ROAMLY.bat
│
├── services/
│   └── osm_service.py
│
├── scripts/
│   ├── preprocess.py
│   ├── import_stays.py
│   └── repair_database.py
│
├── templates/
│   ├── index.html
│   ├── results.html
│   ├── signup.html
│   └── stay_details.html
│
├── static/
│   ├── css/
│   │   └── style.css
│   ├── js/
│   │   ├── app.js
│   │   ├── results.js
│   │   ├── stay-details.js
│   │   └── journey-theme.js
│   └── images/
│       └── fallback/
│
└── data/
    ├── raw/
    ├── processed/
    └── osm_cache/
```

## Run the project on Windows

### 1. Check the database file

The application expects a file named `travel_stay.db` in the main project folder.

The database is excluded from Git using `.gitignore`, so it may not appear when you clone the repository. Copy your existing V15 `travel_stay.db` backup into the project root. Keep another backup in a safe location.

Do not run the preprocessing script to create the live database during normal setup. It is a separate data-preparation script and writes to `travel_stay_preprocessed.db`.

### 2. Start Roamly

Double-click:

```text
START_ROAMLY.bat
```

The launcher creates a `.venv` folder, installs the packages from `requirements.txt` if needed, and starts Flask.

### 3. Open the application

Visit:

```text
http://127.0.0.1:5000
```

### Run manually from PowerShell

Open PowerShell in the project folder and run:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## How the recommendation system works

Roamly uses a combination of text matching and structured information.

1. The recommendation engine reads stays, destinations and nearby places from SQLite.
2. It combines useful text fields such as property name, type, description, facilities, city and address.
3. TF-IDF converts the text into numbers that can be compared.
4. Cosine similarity measures how closely the property text matches the user's search.
5. Other factors, such as distance, property type, review rating, amenities and review count, are added when the data is available.
6. The weighted score is calculated using only the factors that have usable information for that property.
7. Results are sorted by the final score. When a nearby place is selected, distance is also used to help order stays.

The recommendation weights are defined near the top of `recommendation_engine.py`. Their total is 100:

| Factor | Weight |
| --- | ---: |
| Location and proximity | 30 |
| Preference match | 25 |
| Property type | 15 |
| Guest rating | 15 |
| Requested amenities | 10 |
| Review confidence | 5 |

The score is a relative fit ranking based on the available dataset information. It is not a probability that a guest will enjoy the property.

## Useful scripts

These scripts are for data maintenance. They are not part of normal application startup.

### Prepare the original dataset

```powershell
.\.venv\Scripts\python.exe scripts/preprocess.py
```

This reads the raw accommodation sample and city reference file, cleans the data, and creates a separate preprocessed database and CSV files. It does not write to the live `travel_stay.db` file.

### Add new accommodation records

```powershell
.\.venv\Scripts\python.exe scripts/import_stays.py data/raw/new_stays.csv
```

The importer tries to match a city using city, state and country. It avoids duplicate records and leaves uncertain location matches unresolved instead of guessing.

### Repair missing database mappings

```powershell
.\.venv\Scripts\python.exe scripts/repair_database.py
```

The repair script creates a backup before making database changes. Run it only when you have a specific database repair task.

## Optional semantic matching

The default recommendation engine uses TF-IDF. A Sentence Transformer model is optional.

To install it:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

Then enable it before starting Flask:

```powershell
$env:ROAMLY_ENABLE_SEMANTIC = "1"
.\.venv\Scripts\python.exe app.py
```

When the optional model is unavailable, the application falls back to TF-IDF.

## Important data limitations

- The accommodation source is a historical sample with a crawl date of 2016-09-01.
- The dataset does not contain a reliable nightly price field.
- Recommendations do not show live hotel prices or confirm live room availability.
- Booking.com links open a search for the property and location. The user must confirm the exact listing and current details on Booking.com.
- Distances shown by the recommendation engine are straight-line estimates, not walking or driving distances.
- OpenStreetMap imports depend on public service availability and usage limits.

## Security note

For local development, Flask has a fallback secret key so the project can start without extra configuration. Before deploying the application publicly, set a private `ROAMLY_SECRET_KEY` environment variable and do not commit it to GitHub.

## V16 code style

The code uses descriptive variable and function names, separate imports, normal indentation, small helper functions where practical, and comments for the important processing steps. The aim is to keep the implementation understandable without adding unnecessary frameworks or changing the project's basic design.
