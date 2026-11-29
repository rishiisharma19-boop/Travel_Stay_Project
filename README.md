# Roamly | Final v7 package

Roamly is a Flask + SQLite travel and accommodation recommendation assistant. This package consolidates the v7 planning modes, adaptive questions, destination/attraction suggestions, weighted fit explanations, semantic matching support, map integration, contextual fallback images and results refinement panel.

## Before installing

1. Stop the running Flask server with `Ctrl+C`.
2. Make a backup copy of your current `travel_stay.db` and project folder.
3. Extract this ZIP into `C:\Users\pawan\Desktop\travel_stay_assistant` and allow the included code/assets to replace earlier versions.
4. **Keep your existing `.venv`, `travel_stay.db`, original datasets and any local CSV files.** The database is deliberately not included in this ZIP.

## Start Roamly (Windows PowerShell)

```powershell
cd C:\Users\pawan\Desktop\travel_stay_assistant
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open `http://127.0.0.1:5000` and hard-refresh with `Ctrl+F5`.

You can also double-click `START_ROAMLY.bat` from the project folder after dependencies are installed.

## Optional semantic model

The base system uses TF-IDF + cosine similarity and remains usable without an internet connection. To enable the optional Sentence Transformers model:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

The first model load downloads `sentence-transformers/all-MiniLM-L6-v2` and may take a while. If the package/model is unavailable, the engine falls back to TF-IDF. No API key is required.

## What's included

- Three planning modes: destination-to-stay, stay-to-destination and complete-trip planning.
- Contextual follow-up questions and attraction autocomplete from the local places table.
- Weighted hotel fit score with missing-data adjustment and a clickable score breakdown.
- Destination and complete-trip fit explanations.
- Duration, travel-period, landscape, region, purpose, companion and pace context signals. These are broad heuristics, not weather or feasibility forecasts.
- OSM POI/accommodation import service and CSV stay importer.
- Leaflet map with OpenStreetMap attribution.
- Distinct destination-contextual AI-generated fallback image assignments when verified property images are unavailable.
- Results refinement section below recommendations; page scrolling remains enabled.

## Data and limitations

- Existing source accommodation data may be historical. Do not interpret it as live prices, availability or current reviews.
- OpenStreetMap data is community-maintained and may be incomplete. Attribute OpenStreetMap contributors when displaying its data.
- AI-generated fallback images are illustrative and are not photographs of the named hotel.
- Distances are straight-line Haversine estimates, not walking/driving routes.
- Booking.com search links are search links, not guaranteed direct property listing URLs.
- Trip duration and travel period affect broad ranking heuristics only. There is no live weather, traffic or itinerary feasibility integration.

## Troubleshooting

- If the browser cannot connect, confirm the terminal says Flask is running and open `http://127.0.0.1:5000`.
- If port 5000 is occupied, close the other Flask process before starting again.
- If the UI looks unchanged, press `Ctrl+F5`.
- If Sentence Transformers fails to download, remove/skip the optional `requirements-ml.txt` installation. Base TF-IDF recommendations continue to work.
- Never rerun `scripts/preprocess.py` just to install an app update. It rebuilds the database from source data.

## Verification

This package was checked for Python syntax, JavaScript syntax, ZIP integrity, and recommendation-engine smoke tests against a copy of the existing database. A full browser test on the user's Windows machine is not possible from this build environment.
