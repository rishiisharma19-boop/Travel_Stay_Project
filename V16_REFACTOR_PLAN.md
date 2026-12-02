# Roamly V16: Student-Friendly Code Refactor

This branch is based on the V15 project. The main branch is not changed.

## Refactoring goals
- Format Python, JavaScript, HTML and CSS consistently.
- Use clear names and straightforward control flow.
- Add short comments for important logic, especially the recommendation score and OSM flow.
- Keep the existing Flask routes, JSON response fields, database tables and browser interactions compatible.
- Keep the recommendation weights and ranking behaviour unchanged unless a separate bug is clearly identified and documented.
- Keep existing images and data files unchanged.
- Preserve database safety: no automatic database rebuild, destructive migration or overwrite of user data at startup.

## Files to review
- app.py
- recommendation_engine.py
- services/osm_service.py
- static/js/*.js
- templates/*.html
- static/css/style.css
- scripts/*.py
- requirements and Windows launcher

## Validation checklist
- Python syntax compilation
- JavaScript syntax checks
- HTML and local asset reference checks
- SQLite integrity check on a copy of the database
- Flask route and API smoke tests
- Recommendation smoke tests for destination-to-stay, stay-to-destination and complete-trip modes

## Notes
The V15 source also contains large datasets and many image assets. These should be retained as data/assets rather than reformatted or rewritten. Binary files and generated cache folders should not be modified.
