ROAMLY V6 - ADAPTIVE QUESTIONS + ATTRACTION AUTOCOMPLETE + DISCOVERY FIXES

WHAT CHANGED
1. Attraction autocomplete:
   - Type a place such as "Hidimba Temple" after selecting Manali.
   - Suggestions are searched from the local places table using accent-insensitive and token-based matching.
   - Starter landmarks are seeded for Manali, Ujjain, Ooty and Goa so autocomplete is useful before an OSM refresh.
   - Selecting a suggestion sends the canonical place name to the recommendation engine.
2. "Help me choose a place":
   - Now asks about trip purpose, landscape, climate, region and companions.
   - Destination discovery groups by city/state/country instead of depending on destination_id, and excludes unmapped rows from destination discovery to avoid recommending arbitrary property localities.
   - Adds a transparent geographic context rerank for region, landscape and climate.
3. "Plan the whole trip":
   - Now asks seven relevant questions: purpose, companions, duration, travel period, landscape, region and pace.
   - These answers are included in destination and stay ranking context.
4. Destination-to-stay:
   - Adds companions and stay priority follow-up questions.
   - Ujjain, Goa and Ooty keep their destination-specific questions.
5. Property-type numeric codes display as "Accommodation" rather than raw values such as 204.

INSTALL
1. Stop Flask (Ctrl+C).
2. Extract this ZIP into your existing travel_stay_assistant folder and replace the included files.
3. Keep your existing .venv and travel_stay.db. The ZIP intentionally does not include a database.
4. Run in PowerShell from the project folder:
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   .\.venv\Scripts\python.exe app.py
5. Open http://127.0.0.1:5000 and hard-refresh with Ctrl+F5.

ATTRACTION DATA
Autocomplete searches the local OSM/curated places table. For places not yet present, use the existing "Refresh OpenStreetMap data for this city" button. Public map data coverage varies. Distances are straight-line estimates.

NOTES
- No hotel database rebuild or preprocessing is required.
- Do not delete travel_stay.db.
- Destination discovery is limited to stays with a mapped destination_id; this avoids treating unmatched property locality names as destinations.
- Context reranking is a transparent heuristic, not a trained classifier. It should be evaluated with test scenarios and user feedback.
