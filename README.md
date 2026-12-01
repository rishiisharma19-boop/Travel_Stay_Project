# Roamly V9 Complete Upgrade (from V7)

This is the **complete Roamly project**, not a small patch. It consolidates the V7 project with the data/database repair, recommendation-engine performance and scoring updates, safer CSV importer, OpenStreetMap service fixes, and the refreshed responsive frontend with light/dark mode.

## What is included

- Complete Flask application and Windows launcher (`START_ROAMLY.bat`).
- Repaired SQLite database (`travel_stay.db`) with the existing stay catalogue, expanded destination mappings, and the `places` / `stay_place_distances` tables.
- Optimised recommendation engine with explainable weighted fit scoring, missing-data-aware score normalisation, cached TF-IDF features, and shared scoring work across trip modes.
- Safer incremental CSV importer and database repair utility.
- OpenStreetMap import service and its cache directory.
- Updated frontend: adaptive questions, destination suggestions, results and refinement UI, map support, responsive layout, visual polish, and persistent light/dark theme toggle.
- V9 account onboarding with sign-up/login, hashed passwords and a redirect to the three-mode trip planner. Guest access remains available.
- Complete Trip result cards expand to reveal recommended stay details and Booking.com search links.
- Ten distinct general destination images plus dedicated imagery/mappings for more Indian destinations.
- Improved light-mode text contrast and surface colors.
- Raw and processed datasets needed by the project.

## Install from V7

**Recommended: keep your V7 folder as a backup and extract this ZIP into a new folder.** This is a full project package, so you do not need to apply any earlier V2-V7 upgrade ZIPs or copy files individually.

1. Stop the currently running Roamly server (`Ctrl+C`).
2. Keep your existing V7 folder unchanged as a rollback copy.
3. Create a new folder, for example `Roamly_V9`, and extract the entire ZIP into it. The `app.py`, `travel_stay.db`, `templates`, `static`, `services`, `scripts`, and `data` items should be directly inside this folder, not inside an extra nested folder.
4. On Windows, double-click `START_ROAMLY.bat`.
5. The launcher creates `.venv` if needed, installs `requirements.txt`, and starts Flask.
6. Open `http://127.0.0.1:5000` in your browser.

Alternatively, from PowerShell in the extracted project folder:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Then visit `http://127.0.0.1:5000`.

## Database status

The included database has been integrity-checked. It contains 5,392 stay records, 1,601 destination records, 12 curated place records, and the `stay_place_distances` table. 5,369 stays are linked to a destination; 23 remain unmapped because the source data does not provide enough safe location information to assign them reliably. The repair script is included at `scripts/repair_database.py` for maintenance, but **do not run it as part of normal startup**. The supplied database is already repaired.

## Adding more stays

Place a CSV such as `data/raw/new_stays.csv` in the project. Minimum columns: `property_name,city`. Recommended columns:

`property_name,city,state,country,property_type,hotel_stars,review_rating,review_count,hotel_description,hotel_facilities,latitude,longitude,address,pageurl,image_url`

Run:

```powershell
.\.venv\Scripts\python.exe scripts/import_stays.py data/raw/new_stays.csv
```

The importer matches using normalized location fields, only uses city-only matching when the match is unique, avoids duplicate properties, and leaves uncertain location mappings unresolved rather than guessing. Restart Flask after importing so the in-memory recommendation features reload.

Do not rerun preprocessing just to add properties. The preprocessing script rebuilds the database from the original source dataset. Use the incremental importer above for additions.

## Optional semantic matching

The default TF-IDF recommendation path works without the optional semantic model. To enable semantic matching, run:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
```

The first semantic-model use downloads `sentence-transformers/all-MiniLM-L6-v2` and requires an internet connection. If the package or model is unavailable, the app falls back to TF-IDF.

## Important data limitations

- The Booking.com sample is historical (crawl date 2016), not current inventory.
- The source does not contain reliable nightly prices. Roamly does not promise live prices or room availability and does not complete bookings.
- OpenStreetMap coverage is community-maintained and may be incomplete. OSM imports require an internet connection and user-triggered requests.
- Distances used for proximity scoring are straight-line distances, not road or walking routes.
- Some source property types are coded values, so property-type matching is a soft ranking preference rather than a guaranteed strict filter.
- Fallback accommodation artwork is illustrative, not a photograph of the named property. A verified property `image_url` takes priority when available.

## Theme and interface

Use the theme control in the top navigation to switch between light and dark mode. The selected theme is saved in the browser and restored on the next visit. On first visit, Roamly follows the operating system theme preference.


## V9 experience updates
- Added `/signup` and `/login` account pages. New accounts are stored in SQLite with Werkzeug password hashes; email verification and password recovery are not configured, so this is a local prototype account flow.
- After sign-up or login, users land on the main planner and can choose one of the three recommendation modes. Guest access remains available.
- Complete Trip results now expand to show full stay cards, including property details and the same Booking.com search redirect used by stay recommendations.
- Replaced the ten general fallback images with distinct generated destination scenes and added destination-specific image mappings for Jaipur, Jaisalmer, Meghalaya, Shimla, Varanasi, Kerala, Rishikesh and Manali. Images are illustrative, not verified property photographs.
- Improved light-mode text contrast, surface colors and account navigation.

**Security note:** Set a strong `ROAMLY_SECRET_KEY` environment variable before exposing the app beyond local development. Do not use the prototype account system as production authentication without HTTPS, CSRF protection, email verification, rate limiting and account recovery.


ROAMLY V13 – RECOMMENDATION UX, DESTINATION ALIASES & DARK MODE

CHANGES
1. Planner mode cards now reserve a fixed icon column so icons cannot overlap their titles or descriptions.
2. Discovery shortcuts route:
   - Meghalaya -> Shillong
   - Kerala -> Kochi (catalogue alias maps Kochi to source spelling Cochin)
   - Kashmir -> Srinagar (restricted to Jammu & Kashmir records)
   - The other five shortcuts continue to their named destination.
3. Recommendation descriptions are collapsed by default in all three modes. Each card has its own View more / View less control.
4. Result cards use consistent image height, body layout and equal-height grid rows across all modes.
5. Dark mode now uses a deeper navy palette with brighter body text, clearer hover/focus states and stronger link contrast.
6. Added contextual fallback image aliases for Kochi, Cochin, Shillong and Srinagar.

DATA / RECOMMENDATION CHECKS
The bundled SQLite snapshot was tested with the recommendation engine:
- Destination -> Stay: 5 stays returned for each of the 8 featured shortcuts.
- Stay Preference -> Destination: all 8 destination groups exist in the full ranked candidate pool and have matching stays.
- Complete Trip: all 8 destination groups exist in the full ranked candidate pool and each group contains recommended stays.

Destination targets tested:
Manali, Goa (state-wide inventory), Ooty, Shillong, Jaipur, Kochi (source city alias: Cochin), Udaipur, Srinagar (Jammu & Kashmir).

DATA LIMITATION
The accommodation source is historical sample data. These checks establish matching records in the bundled database, not live room availability, current prices or verified current hotel operations. Displayed fallback images are illustrative, not verified property photographs.
