// Theme preference: remember the visitor's choice between sessions.
(function initTheme() {
    const root = document.documentElement;
    const button = document.getElementById('theme-toggle');
    const meta = document.getElementById('theme-color-meta');

    const stored = (() => {
        try {
            return localStorage.getItem('roamly-theme');
        } catch (_) {
            return null;
        }
    })();

    const preferred = window.matchMedia &&
        window.matchMedia('(prefers-color-scheme: dark)').matches
        ? 'dark'
        : 'light';

    function apply(theme) {
        root.dataset.theme = theme;
        root.style.colorScheme = theme;

        if (meta) {
            meta.setAttribute(
                'content',
                theme === 'dark' ? '#101923' : '#f7f9fc'
            );
        }

        if (button) {
            const dark = theme === 'dark';

            button.setAttribute(
                'aria-label',
                dark ? 'Switch to light mode' : 'Switch to dark mode'
            );

            button.setAttribute('aria-pressed', String(dark));
            button.title = dark ? 'Switch to light mode' : 'Switch to dark mode';

            button.innerHTML = `
                <span class="theme-icon" aria-hidden="true">${dark ? '☀' : '☾'}</span>
                <span class="theme-label">${dark ? 'Light mode' : 'Dark mode'}</span>
            `;
        }
    }

    apply(stored === 'dark' || stored === 'light' ? stored : preferred);

    button?.addEventListener('click', () => {
        const next = root.dataset.theme === 'dark' ? 'light' : 'dark';

        apply(next);

        try {
            localStorage.setItem('roamly-theme', next);
        } catch (_) {}
    });
})();


// Main application state
const state = {
    mode: "destination_to_stay",
    selectedCity: null,
    timer: null,
    placeTimer: null,
    questionAnswers: {},
    map: null,
    questionRequest: 0
};


// Frequently used HTML elements
const $ = id => document.getElementById(id);

const modeCards = document.querySelectorAll(".mode-card");
const cityInput = $("city-input");
const destinationField = $("destination-field");
const suggestions = $("destination-suggestions");
const form = $("recommend-form");
const submitButton = $("submit-button");
const errorBox = $("form-error");
const resultsSection = $("results-section");
const resultsContainer = $("results-container");

const modeTitles = {
    destination_to_stay: "First, choose your destination",
    stay_to_destination: "What kind of stay are you imagining?",
    complete_trip: "Let's find your next getaway"
};


// Change recommendation mode
modeCards.forEach(card => {
    card.addEventListener("click", () => {

        modeCards.forEach(item => {
            item.classList.remove("active");
            item.setAttribute("aria-selected", "false");
        });

        card.classList.add("active");
        card.setAttribute("aria-selected", "true");

        state.mode = card.dataset.mode;
        state.questionAnswers = {};
        state.questionRequest++;

        $("form-title").textContent = modeTitles[state.mode];

        destinationField.classList.toggle(
            "hidden",
            state.mode !== "destination_to_stay"
        );

        cityInput.required = state.mode === "destination_to_stay";

        if (state.mode !== "destination_to_stay") {
            state.selectedCity = null;
            cityInput.value = "";
            suggestions.classList.add("hidden");
        }

        const buttonText =
            state.mode === "stay_to_destination"
                ? "Find my match"
                : state.mode === "complete_trip"
                    ? "Plan my trip"
                    : "Find my recommendations";

        submitButton.querySelector("span").textContent = buttonText;

        loadQuestions();
        clearError();
        resultsSection.classList.add("hidden");
    });
});


// Search destinations while typing
cityInput.addEventListener("input", () => {
    state.selectedCity = null;
    state.questionAnswers = {};

    clearTimeout(state.timer);

    const q = cityInput.value.trim();

    if (q.length < 2) {
        suggestions.classList.add("hidden");
        $('followups').classList.add('hidden');
        return;
    }

    state.timer = setTimeout(() => {
        searchDestinations(q);
    }, 250);
});


// Get matching destinations from Flask
async function searchDestinations(q) {
    try {
        const r = await fetch(`/api/destinations?q=${encodeURIComponent(q)}`);

        if (!r.ok) {
            throw Error();
        }

        const items = await r.json();

        suggestions.innerHTML = "";

        if (!items.length) {
            suggestions.innerHTML =
                '<div class="suggestion-item">No matching destination found.</div>';
        } else {
            items.forEach(item => {
                const b = document.createElement("button");

                b.type = "button";
                b.className = "suggestion-item";

                b.innerHTML = `
                    <strong>${esc(titleCase(item.city || ""))}</strong>
                    <small>${esc([item.state, item.country].filter(Boolean).join(", "))}</small>
                `;

                b.addEventListener("click", () => {
                    state.selectedCity = item.city;
                    cityInput.value = titleCase(item.city);

                    suggestions.classList.add("hidden");
                    loadQuestions();
                });

                suggestions.appendChild(b);
            });
        }

        suggestions.classList.remove("hidden");

    } catch (e) {
        showError("Could not search destinations. Check that Flask is running.");
    }
}


// Hide destination suggestions when clicking outside
document.addEventListener("click", e => {
    if (!destinationField.contains(e.target)) {
        suggestions.classList.add("hidden");
    }
});


// Change available preferences according to destination
function adaptPreferences(city) {
    const c = String(city || '').trim().toLowerCase();

    const grid = document.querySelector('.pref-grid');

    if (!grid) {
        return;
    }

    const previouslyChecked = [
        ...grid.querySelectorAll('input:checked')
    ].map(x => x.value);

    state.selectedPreferences = [
        ...new Set([
            ...(state.selectedPreferences || []),
            ...previouslyChecked
        ])
    ];

    const defs = [
        ['mountain view', '⛰  Mountain views',
            ['ooty', 'manali', 'shimla', 'srinagar', 'mussoorie', 'darjeeling', 'munnar']],

        ['beach access', '🏖  Near beaches',
            ['goa', 'puri', 'varkala', 'kovalam', 'gokarna', 'alleppey']],

        ['wifi', '⌁  Wi-Fi', []],
        ['parking', '▣  Parking', []],
        ['restaurant', '♨  Restaurant', []],
        ['swimming pool', '◉  Swimming pool', []],
        ['air conditioning', '❄  Air conditioning', []],
        ['family friendly', '♡  Family friendly', []],

        ['nature', '✿  Nature & outdoors',
            ['ooty', 'manali', 'shimla', 'srinagar', 'mussoorie', 'darjeeling', 'munnar']]
    ];

    grid.innerHTML = '';

    defs.forEach(([value, label, cities]) => {

        if (cities.length && !cities.includes(c)) {
            return;
        }

        if (
            value === 'mountain view' &&
            ['ujjain', 'goa', 'varanasi', 'haridwar', 'ayodhya', 'mathura', 'vrindavan'].includes(c)
        ) {
            return;
        }

        if (value === 'beach access' && c !== 'goa' && !cities.includes(c)) {
            return;
        }

        const l = document.createElement('label');
        const input = document.createElement('input');

        input.type = 'checkbox';
        input.value = value;

        if ((state.selectedPreferences || []).includes(value)) {
            input.checked = true;
        }

        input.addEventListener('change', () => {
            state.selectedPreferences = [
                ...grid.querySelectorAll('input:checked')
            ].map(x => x.value);
        });

        const i = document.createElement('i');

        l.append(input, i, document.createTextNode(label));
        grid.appendChild(l);
    });
}


// Load questions from the backend
async function loadQuestions() {
    const requestId = ++state.questionRequest;

    const city = state.selectedCity || cityInput.value.trim();

    if (state.mode === 'destination_to_stay') {
        adaptPreferences(city);
    }

    if (state.mode === 'destination_to_stay' && !city) {
        $('followups').classList.add('hidden');
        return;
    }

    try {
        const url = `/api/questions?city=${encodeURIComponent(city)}&mode=${state.mode}&purpose=${encodeURIComponent(state.questionAnswers.purpose || '')}`;

        const r = await fetch(url);

        if (!r.ok) {
            throw Error(`Questions request failed (${r.status})`);
        }

        const data = await r.json();

        if (requestId !== state.questionRequest) {
            return;
        }

        renderQuestions(data);

    } catch (e) {
        if (requestId !== state.questionRequest) {
            return;
        }

        $('followups').classList.add('hidden');
        showError('Could not load trip questions. Please try again.');
    }
}


// Display questions received from Flask
function renderQuestions(data) {
    const wrap = $('followup-fields');

    wrap.innerHTML = '';

    (data.questions || []).forEach(q => {
        const field = document.createElement('div');

        field.className = 'followup-field';

        const label = document.createElement('label');

        label.textContent = q.label;
        label.htmlFor = `q-${q.id}`;

        field.append(label);

        let input;

        if (q.type === 'select') {
            input = document.createElement('select');

            const blank = document.createElement('option');

            blank.value = '';
            blank.textContent = 'Choose an option';

            input.appendChild(blank);

            (q.options || []).forEach(opt => {
                const o = document.createElement('option');

                if (typeof opt === 'string') {
                    o.value = opt;
                    o.textContent = opt;
                } else {
                    o.value = opt.value;
                    o.textContent = opt.label;
                }

                input.appendChild(o);
            });

            if (q.default !== undefined && !state.questionAnswers[q.id]) {
                input.value = q.default;
                state.questionAnswers[q.id] = q.default;
            }

        } else {
            input = document.createElement('input');

            input.type = 'text';

            input.placeholder = q.placeholder ||
                (q.id === 'attraction'
                    ? 'Start typing a temple, beach, viewpoint or area…'
                    : 'Type your answer');
        }

        input.id = `q-${q.id}`;
        input.value = state.questionAnswers[q.id] ?? input.value;

        input.addEventListener(
            q.type === 'select' ? 'change' : 'input',
            () => {
                state.questionAnswers[q.id] = input.value;

                if (q.id === 'purpose') {
                    state.questionAnswers.attraction = '';
                    loadQuestions();
                }

                if (q.id === 'attraction') {
                    loadPlaceSuggestions(input, field);
                }
            }
        );

        field.appendChild(input);
        wrap.appendChild(field);

        if (q.id === 'attraction' && q.type !== 'select') {
            const list = document.createElement('div');

            list.className = 'suggestions place-suggestions hidden';
            list.id = 'attraction-suggestions';

            field.appendChild(list);

            if (input.value) {
                loadPlaceSuggestions(input, field);
            }
        }
    });

    $('context-note').textContent = data.context || '';

    $('followups').classList.toggle(
        'hidden',
        !(data.questions || []).length
    );
}


// Search nearby places for attraction suggestions
async function loadPlaceSuggestions(input, field) {
    const city = state.selectedCity || cityInput.value.trim();
    const q = input.value.trim();

    const list = field.querySelector('.place-suggestions');

    if (!list || !city || q.length < 2) {
        if (list) {
            list.classList.add('hidden');
        }

        return;
    }

    clearTimeout(state.placeTimer);

    state.placeTimer = setTimeout(async () => {
        try {
            const r = await fetch(
                `/api/places/search?city=${encodeURIComponent(city)}&q=${encodeURIComponent(q)}`
            );

            if (!r.ok) {
                throw Error();
            }

            const items = await r.json();

            list.innerHTML = '';

            if (!items.length) {
                list.innerHTML =
                    '<div class="suggestion-item">No mapped match yet. Try another spelling or refresh OpenStreetMap data.</div>';

            } else {
                items.forEach(place => {
                    const b = document.createElement('button');

                    b.type = 'button';
                    b.className = 'suggestion-item';

                    b.innerHTML = `
                        <strong>${esc(place.name)}</strong>
                        <small>${esc(place.category || 'Nearby place')}</small>
                    `;

                    b.addEventListener('click', () => {
                        input.value = place.name;
                        state.questionAnswers.attraction = place.name;

                        list.classList.add('hidden');
                    });

                    list.appendChild(b);
                });
            }

            list.classList.remove('hidden');

        } catch (e) {
            list.innerHTML =
                '<div class="suggestion-item">Could not load nearby places.</div>';

            list.classList.remove('hidden');
        }
    }, 180);
}


async function loadQuestionsForPurpose() {
    await loadQuestions();
}


// Submit recommendation form
form.addEventListener("submit", async e => {
    e.preventDefault();

    clearError();

    const preferences = [
        ...document.querySelectorAll(".pref-grid input:checked")
    ].map(x => x.value);

    const payload = {
        mode: state.mode,

        city: state.mode === 'destination_to_stay'
            ? (state.selectedCity || cityInput.value.trim())
            : null,

        property_type: $('property-type').value || null,

        preferences,

        ...state.questionAnswers
    };

    if (state.mode === 'destination_to_stay' && !payload.city) {
        showError('Please choose a destination before searching.');
        cityInput.focus();
        return;
    }

    if (
        state.mode === 'destination_to_stay' &&
        (
            !state.selectedCity ||
            state.selectedCity.trim().toLowerCase() !== payload.city.trim().toLowerCase()
        )
    ) {
        showError(
            'Please select a destination from the suggestions so we can match the correct location.'
        );

        cityInput.focus();
        return;
    }

    const requiredByMode = {
        stay_to_destination: ['purpose', 'landscape', 'region'],

        complete_trip: [
            'purpose',
            'companions',
            'duration',
            'travel_month',
            'landscape',
            'region',
            'pace'
        ]
    };

    const missing = (requiredByMode[state.mode] || [])
        .filter(k => !String(payload[k] ?? '').trim());

    if (missing.length) {
        const labels = {
            purpose: 'trip purpose',
            companions: 'travellers',
            duration: 'trip duration',
            travel_month: 'travel month',
            landscape: 'destination type',
            region: 'region',
            pace: 'travel pace'
        };

        showError(
            `Please answer: ${missing.map(k => labels[k] || k).join(', ')}.`
        );

        const first = document.getElementById(`q-${missing[0]}`);

        if (first) {
            first.focus();
        }

        return;
    }

    submitButton.disabled = true;

    const idle =
        state.mode === 'stay_to_destination'
            ? 'Find my match'
            : state.mode === 'complete_trip'
                ? 'Plan my trip'
                : 'Find my recommendations';

    submitButton.querySelector('span').textContent = 'Finding your matches...';

    try {
        const r = await fetch('/api/recommend', {
            method: 'POST',

            headers: {
                'Content-Type': 'application/json'
            },

            body: JSON.stringify(payload)
        });

        const data = await r.json();

        if (!r.ok || data.status !== 'success') {
            throw Error(data.message || 'Could not generate recommendations.');
        }

        if (!Array.isArray(data.results) || !data.results.length) {
            throw Error(
                'No destinations matched these answers. Try a different region or destination style.'
            );
        }

        sessionStorage.setItem('roamlyLatestResults', JSON.stringify(data));

        window.location.href = '/results';

    } catch (err) {
        showError(err.message || 'Something went wrong while finding your match.');

    } finally {
        submitButton.disabled = false;
        submitButton.querySelector('span').textContent = idle;
    }
});


// Scroll back to the planner
$('edit-search').addEventListener('click', () => {
    $('planner').scrollIntoView({
        behavior: 'smooth'
    });
});


// Import OpenStreetMap data
$('import-osm').addEventListener('click', async () => {
    const city = state.selectedCity || cityInput.value.trim();

    if (!city) {
        showError('Choose a city first.');
        return;
    }

    const btn = $('import-osm');

    btn.disabled = true;
    btn.textContent = 'Importing city map data...';

    try {
        const r = await fetch('/api/osm/import-city', {
            method: 'POST',

            headers: {
                'Content-Type': 'application/json'
            },

            body: JSON.stringify({ city })
        });

        const d = await r.json();

        if (!r.ok) {
            throw Error(d.message || 'OSM import failed');
        }

        btn.textContent = `Imported ${d.records_received} places`;

        showError('');

        alert(
            `OpenStreetMap import complete. ${d.records_received} places received; ${d.osm_accommodations_added || 0} accommodation records added. Search again to use the refreshed data.`
        );

    } catch (e) {
        showError(e.message);

    } finally {
        btn.disabled = false;

        if (btn.textContent === 'Importing city map data...') {
            btn.textContent = 'Refresh OpenStreetMap data for this city';
        }
    }
});


// Display recommendation results
function renderResults(data) {
    resultsContainer.innerHTML = '';

    const items = data.results || [];

    const titles = {
        destination_to_stay: 'Stays picked for your destination',
        stay_to_destination: 'Places worth exploring',
        complete_trip: 'Your trip ideas'
    };

    $('results-title').textContent = titles[data.mode];

    $('results-subtitle').textContent =
        `${items.length} result${items.length === 1 ? '' : 's'} found based on your preferences.`;

    if (!items.length) {
        resultsContainer.innerHTML =
            '<div class="empty">No matches found. Try another destination or remove a few preferences.</div>';

        hideMap();
        return;
    }

    if (data.mode === 'destination_to_stay') {
        assignFallbackImages(items);
    }

    items.forEach(item => {
        const card =
            data.mode === 'destination_to_stay'
                ? stayCard(item)
                : data.mode === 'stay_to_destination'
                    ? destinationCard(item)
                    : tripCard(item);

        resultsContainer.appendChild(card);
    });

    if (data.mode === 'destination_to_stay') {
        renderMap(items, data.target_place);
    } else {
        hideMap();
    }

    renderRefinePanel(data.mode);
}


// Create a stay recommendation card
function stayCard(s) {
    const card = document.createElement('article');

    card.className = 'result-card';

    const location = [
        titleCase(s.city || ''),
        s.state,
        s.country
    ].filter(Boolean).join(', ');

    const rating = num(s.review_rating);
    const stars = num(s.hotel_stars);
    const score = num(s.recommendation_score);
    const distance = num(s.distance_km);

    const fac = [];

    if (s.has_wifi) fac.push('Wi-Fi');
    if (s.has_parking) fac.push('Parking');
    if (s.has_restaurant) fac.push('Restaurant');
    if (s.has_pool) fac.push('Pool');
    if (s.has_air_conditioning) fac.push('Air conditioning');

    const isOsm = String(s.record_key || '').startsWith('osm:');

    const url = isOsm
        ? safeUrl(s.pageurl)
        : `https://www.booking.com/searchresults.html?ss=${encodeURIComponent((s.property_name || '') + ' ' + (s.city || ''))}`;

    const hasActualImage = validImageUrl(s.image_url);

    const visualUrl = hasActualImage
        ? s.image_url
        : (s._fallback_image || imageForStay(s));

    const breakdown = s.score_breakdown || {};
    const coverage = num(s.score_coverage);

    card.innerHTML = `
        <div class="card-visual"
            role="img"
            aria-label="${hasActualImage ? 'Property image' : 'AI-generated illustrative accommodation image'}"
            style="background-image:url('${attr(visualUrl)}')">

            <span class="visual-tag">${esc(formatPropertyType(s.property_type))}</span>

            <span class="image-source-tag">
                ${hasActualImage ? 'Property photo' : 'AI illustration'}
            </span>
        </div>

        <div class="card-body">

            <div class="card-location">
                ${esc(location || 'Destination stay')}
            </div>

            <h3>${esc(s.property_name || 'Accommodation')}</h3>

            <div class="description-preview-wrap">
                <p class="card-description">
                    ${esc(s.hotel_description || s.address || 'Explore this accommodation option.')}
                </p>

                <button type="button"
                    class="description-toggle"
                    aria-expanded="false">
                    View more <span>＋</span>
                </button>
            </div>

            <div class="card-full-description hidden">
                ${esc(s.hotel_description || s.address || 'No additional property description is available in the dataset.')}
            </div>

            <div class="card-meta">
                ${rating !== null ? `<span class="meta-pill">★ ${rating.toFixed(1)} / 10 rating</span>` : ''}

                ${stars !== null ? `<span class="meta-pill">${stars} star property</span>` : ''}

                ${distance !== null ? `<span class="meta-pill">${distance.toFixed(2)} km from selected place</span>` : ''}

                ${fac.slice(0, 3).map(x => `<span class="meta-pill">${esc(x)}</span>`).join('')}
            </div>

            <div class="card-bottom">

                <div class="score-wrap">
                    <span class="score">
                        ${score !== null ? `Match ${(score * 100).toFixed(0)}%` : 'Recommended match'}
                    </span>

                    <button type="button"
                        class="score-info"
                        aria-label="How this match score was calculated"
                        title="How this score is calculated">
                        i
                    </button>

                    ${coverage !== null
                        ? `<small class="score-coverage">Data coverage ${(coverage * 100).toFixed(0)}%</small>`
                        : ''}
                </div>

                ${url
                    ? `<a class="card-link" href="${attr(url)}" target="_blank" rel="noopener noreferrer">${isOsm ? 'View on OpenStreetMap' : 'Search this hotel on Booking.com'} ↗</a>`
                    : '<span class="card-link">Explore stay</span>'}
            </div>
        </div>
    `;

    const info = card.querySelector('.score-info');

    info.addEventListener('click', () => {
        showScoreExplanation(s, breakdown);
    });

    const more = card.querySelector('.description-toggle');
    const full = card.querySelector('.card-full-description');

    more.addEventListener('click', () => {
        const opening = full.classList.contains('hidden');

        full.classList.toggle('hidden', !opening);
        more.setAttribute('aria-expanded', String(opening));

        more.innerHTML = opening
            ? 'View less <span>−</span>'
            : 'View more <span>＋</span>';
    });

    return card;
}


// Show the calculation behind a stay's score
function showScoreExplanation(stay, breakdown) {
    const data = breakdown.factors || {};

    const coverage =
        num(breakdown.coverage) ??
        num(stay.score_coverage) ??
        0;

    const rows = Object.entries(data).map(([key, f]) => `
        <div class="score-detail-row">
            <div>
                <strong>${esc(f.label || key)}</strong>

                <small>
                    ${(Number(f.value || 0) * 100).toFixed(0)}% factor score
                    × ${Number(f.weight || 0)}% weight
                </small>
            </div>

            <b>${Number(f.contribution || 0).toFixed(1)} pts</b>
        </div>
    `).join('');

    const missing = Number(
        breakdown.missing_weight ?? Math.round((1 - coverage) * 100)
    );

    let modal = document.getElementById('score-explanation-modal');

    if (!modal) {
        modal = document.createElement('div');

        modal.id = 'score-explanation-modal';
        modal.className = 'score-modal hidden';

        modal.innerHTML = `
            <div class="score-modal-backdrop"></div>

            <section class="score-modal-panel"
                role="dialog"
                aria-modal="true"
                aria-labelledby="score-modal-title">

                <button class="score-modal-close"
                    type="button"
                    aria-label="Close">
                    ×
                </button>

                <div class="eyebrow">ROAMLY SCORE BREAKDOWN</div>

                <h3 id="score-modal-title"></h3>

                <div class="score-modal-content"></div>
            </section>
        `;

        document.body.appendChild(modal);

        modal.querySelector('.score-modal-close').addEventListener('click', () => {
            modal.classList.add('hidden');
        });

        modal.querySelector('.score-modal-backdrop').addEventListener('click', () => {
            modal.classList.add('hidden');
        });
    }

    modal.querySelector('#score-modal-title').textContent =
        stay.property_name || 'Match score';

    modal.querySelector('.score-modal-content').innerHTML = `
        <p class="score-modal-intro">
            Your fit score is a weighted ranking of the information available
            for this property. It is not a probability of satisfaction.
        </p>

        <div class="score-modal-total">
            <span>Final fit score</span>
            <strong>${(Number(stay.recommendation_score || 0) * 100).toFixed(0)}%</strong>
        </div>

        <div class="score-detail-list">
            ${rows || '<p>No score factors had enough information to be evaluated.</p>'}
        </div>

        <div class="score-coverage-box">
            <strong>Data coverage: ${(coverage * 100).toFixed(0)}%</strong>

            <p>
                ${missing}% of the original factor weight was unavailable and excluded.
                The remaining factor weights were proportionally rescaled
                to calculate the final score.
            </p>
        </div>

        <p class="score-method">
            ${esc(breakdown.method || 'TF-IDF fallback')}
            <br>
            ${esc(breakdown.formula || 'Final score = weighted available factors / available weights')}
        </p>
    `;

    modal.classList.remove('hidden');
}


// Close the score modal with Escape key
document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
        const modal = document.getElementById('score-explanation-modal');

        if (modal) {
            modal.classList.add('hidden');
        }
    }
});


// Convert destination name into a display-friendly format
function displayDestinationName(city) {
    const n = String(city || '').trim();

    return /^cochin$/i.test(n) ? 'Kochi' : titleCase(n);
}


// Create a destination recommendation card
function destinationCard(d) {
    const card = document.createElement('article');

    card.className = 'result-card';

    const city = displayDestinationName(d.city || '');
    const score = num(d.match_score);
    const count = Number(d.matching_stays || 0);

    card.innerHTML = `
        <div class="card-visual"
            role="img"
            aria-label="Illustrative image of ${esc(city)} region"
            style="background-image:url('${imageForDestination(city)}')">

            <span class="visual-tag">Destination idea</span>
            <span class="image-source-tag">AI illustration</span>
        </div>

        <div class="card-body">

            <div class="card-location">
                ${esc(d.state || 'Explore India')}
            </div>

            <h3>${esc(city || 'Destination')}</h3>

            <div class="description-preview-wrap">
                <p class="card-description">
                    A destination match based on your stay preferences and trip style.
                </p>

                <button type="button"
                    class="description-toggle"
                    aria-expanded="false">
                    View more <span>＋</span>
                </button>
            </div>

            <div class="card-full-description hidden">
                ${esc([city, d.state, d.country].filter(Boolean).join(', '))}.
                The catalogue currently contains ${count} matching accommodation
                records for this destination. Property details are shown only
                when you open an individual stay.
            </div>

            <div class="card-meta">
                <span class="meta-pill">${count} matching properties</span>
            </div>

            <div class="card-bottom">
                <div class="score-wrap">
                    <span class="score">
                        ${score !== null
                            ? `Fit index ${(score * 100).toFixed(0)}/100`
                            : 'Recommended destination'}
                    </span>

                    <button type="button"
                        class="score-info"
                        aria-label="How this destination score was calculated"
                        title="How this score is calculated">
                        i
                    </button>
                </div>
            </div>
        </div>
    `;

    card.querySelector('.score-info').addEventListener('click', () => {
        showAggregateScoreExplanation(
            'Destination fit score',
            score,
            '75% accommodation preference fit + 25% trip-context fit. Accommodation fit is based on available properties in this destination; trip context uses your selected landscape, region, climate, purpose, companions and travel pace.'
        );
    });

    const more = card.querySelector('.description-toggle');
    const full = card.querySelector('.card-full-description');

    more.addEventListener('click', () => {
        const opening = full.classList.contains('hidden');

        full.classList.toggle('hidden', !opening);
        more.setAttribute('aria-expanded', String(opening));

        more.innerHTML = opening
            ? 'View less <span>−</span>'
            : 'View more <span>＋</span>';
    });

    return card;
}


// Create a complete trip recommendation card
function tripCard(t) {
    const d = t.destination || {};
    const card = document.createElement('article');

    card.className = 'result-card trip-result-card';

    const stays = t.recommended_stays || [];
    const score = num(d.match_score);

    card.innerHTML = `
        <div class="card-visual"
            role="img"
            aria-label="Illustrative image of ${esc(displayDestinationName(d.city || 'destination'))}"
            style="background-image:url('${imageForDestination(d.city || '')}')">

            <span class="visual-tag">Complete trip idea</span>
            <span class="image-source-tag">AI illustration</span>
        </div>

        <div class="card-body">

            <div class="card-location">
                ${esc(d.state || 'Explore India')}
            </div>

            <h3>${esc(displayDestinationName(d.city || 'Destination'))}</h3>

            <div class="description-preview-wrap">
                <p class="card-description">
                    A destination and a shortlist of stays matched to your trip preferences.
                </p>

                <button type="button"
                    class="description-toggle trip-details-toggle"
                    aria-expanded="false">
                    View more <span>＋</span>
                </button>
            </div>

            <div class="trip-stays hidden">
                <strong>Suggested stays</strong>

                <ul>
                    ${stays.map(s => `
                        <li>${esc(s.property_name || 'Accommodation')}</li>
                    `).join('')}
                </ul>

                <div class="trip-stay-descriptions">
                    ${stays.slice(0, 3).map(s => `
                        <p>
                            <b>${esc(s.property_name || 'Accommodation')}</b>
                            <br>
                            ${esc(s.hotel_description || s.address || 'No description available.')}
                        </p>
                    `).join('')}
                </div>
            </div>

            <div class="card-bottom">
                <div class="score-wrap">
                    <span class="score">
                        ${score !== null
                            ? `Trip fit ${(score * 100).toFixed(0)}%`
                            : 'Trip idea'}
                    </span>

                    <button type="button"
                        class="score-info"
                        aria-label="How this trip score was calculated"
                        title="How this score is calculated">
                        i
                    </button>
                </div>
            </div>
        </div>
    `;

    const detail = card.querySelector('.trip-stays');
    const toggle = card.querySelector('.trip-details-toggle');

    toggle.addEventListener('click', () => {
        const opening = detail.classList.contains('hidden');

        detail.classList.toggle('hidden', !opening);
        toggle.setAttribute('aria-expanded', String(opening));

        toggle.innerHTML = opening
            ? 'View less <span>−</span>'
            : 'View more <span>＋</span>';
    });

    card.querySelector('.score-info').addEventListener('click', () => {
        showAggregateScoreExplanation(
            'Complete trip fit score',
            score,
            '75% accommodation preference fit + 25% trip-context fit. Context considers purpose, companions, duration, travel month, landscape, region and pace where destination data supports those signals. Duration and month are contextual ranking signals, not live travel-time, weather or availability forecasts.'
        );
    });

    return card;
}


// Show score explanation for destinations and complete trips
function showAggregateScoreExplanation(title, score, description) {
    let modal = document.getElementById('score-explanation-modal');

    if (!modal) {
        modal = document.createElement('div');

        modal.id = 'score-explanation-modal';
        modal.className = 'score-modal hidden';

        modal.innerHTML = `
            <div class="score-modal-backdrop"></div>

            <section class="score-modal-panel"
                role="dialog"
                aria-modal="true"
                aria-labelledby="score-modal-title">

                <button class="score-modal-close"
                    type="button"
                    aria-label="Close">
                    ×
                </button>

                <div class="eyebrow">ROAMLY SCORE BREAKDOWN</div>

                <h3 id="score-modal-title"></h3>

                <div class="score-modal-content"></div>
            </section>
        `;

        document.body.appendChild(modal);

        modal.querySelector('.score-modal-close').addEventListener('click', () => {
            modal.classList.add('hidden');
        });

        modal.querySelector('.score-modal-backdrop').addEventListener('click', () => {
            modal.classList.add('hidden');
        });
    }

    modal.querySelector('#score-modal-title').textContent = title;

    modal.querySelector('.score-modal-content').innerHTML = `
        <p class="score-modal-intro">${esc(description)}</p>

        <div class="score-modal-total">
            <span>Final fit score</span>
            <strong>${score === null ? 'N/A' : (score * 100).toFixed(0) + '%'}</strong>
        </div>

        <div class="score-coverage-box">
            <strong>How to interpret this</strong>

            <p>
                This is a relative ranking score based on available dataset information,
                not a probability of enjoying the trip. The system does not use
                live weather, traffic, hotel prices or availability.
            </p>
        </div>
    `;

    modal.classList.remove('hidden');
}


// Add filters that allow users to refine recommendations
function renderRefinePanel(mode) {
    const wrap = $('refine-fields');

    if (!wrap) {
        return;
    }

    wrap.innerHTML = '';

    const configs = {
        destination_to_stay: [
            ['purpose', 'Trip purpose', [
                'Temple visit',
                'Sightseeing',
                'Family trip',
                'Nature and outdoors',
                'Business',
                'Relaxation'
            ]],

            ['attraction', 'Area or attraction', [
                'No specific attraction',
                'City centre',
                'Temple or landmark',
                'Beach or viewpoint'
            ]],

            ['radius_km', 'Preferred distance', [
                'Within 1 km',
                'Within 3 km',
                'Within 5 km',
                'Flexible'
            ]],

            ['property_type', 'Type of stay', [
                'Any type',
                'Hotel',
                'Resort',
                'Guest house',
                'Homestay',
                'Hostel'
            ]]
        ],

        stay_to_destination: [
            ['landscape', 'Destination style', [
                'Mountains and hill stations',
                'Beaches and coastline',
                'Forests, lakes and greenery',
                'Historic cities and temples',
                'A mix of everything'
            ]],

            ['region', 'Preferred region', [
                'North India',
                'South India',
                'West India',
                'East and Northeast India',
                'Anywhere in India'
            ]],

            ['climate', 'Preferred weather', [
                'Cool weather',
                'Pleasant weather',
                'Warm and sunny',
                'No preference'
            ]],

            ['companions', 'Travelling with', [
                'Solo',
                'Couple',
                'Family with children',
                'Friends',
                'Group'
            ]]
        ],

        complete_trip: [
            ['duration', 'Trip duration', [
                'Weekend (1-2 nights)',
                '3-4 days',
                '5-7 days',
                '8-10 days',
                'More than 10 days'
            ]],

            ['travel_month', 'Travel period', [
                'January-March',
                'April-June',
                'July-September',
                'October-December',
                'Dates are flexible'
            ]],

            ['pace', 'Travel pace', [
                'Slow and relaxed',
                'Balanced',
                'Packed with activities'
            ]],

            ['companions', 'Travelling with', [
                'Solo',
                'Couple',
                'Family with children',
                'Friends',
                'Group'
            ]]
        ]
    };

    (configs[mode] || []).forEach(([id, label, options]) => {
        const box = document.createElement('label');

        box.className = 'refine-field';
        box.textContent = label;

        const select = document.createElement('select');

        select.dataset.key = id;

        select.innerHTML =
            '<option value="">Keep current answer</option>' +
            options.map(v => `<option value="${attr(v)}">${esc(v)}</option>`).join('');

        box.appendChild(select);
        wrap.appendChild(box);
    });
}


// Generate recommendations again using updated filters
$('regenerate-button')?.addEventListener('click', async () => {
    const btn = $('regenerate-button');
    const status = $('refine-status');

    const payload = {
        mode: state.mode,

        city: state.mode === 'destination_to_stay'
            ? (state.selectedCity || cityInput.value.trim())
            : null,

        property_type: $('property-type').value || null,

        preferences: [
            ...document.querySelectorAll('.pref-grid input:checked')
        ].map(x => x.value),

        ...state.questionAnswers
    };

    document.querySelectorAll('#refine-fields select').forEach(el => {
        if (!el.value) {
            return;
        }

        const k = el.dataset.key;

        if (k === 'property_type') {
            payload.property_type = el.value === 'Any type' ? '' : el.value;

        } else if (k === 'radius_km') {
            payload.radius_km = el.value === 'Flexible'
                ? 10
                : Number(el.value.match(/[\d.]+/)?.[0] || 3);

        } else if (k === 'attraction') {
            payload.attraction = el.value === 'No specific attraction' ? '' : el.value;

        } else {
            payload[k] = el.value;
        }
    });

    btn.disabled = true;
    btn.textContent = 'Generating...';

    status.textContent =
        'Keeping your other preferences and refreshing recommendations.';

    try {
        const r = await fetch('/api/recommend', {
            method: 'POST',

            headers: {
                'Content-Type': 'application/json'
            },

            body: JSON.stringify(payload)
        });

        const data = await r.json();

        if (
            !r.ok ||
            data.status !== 'success' ||
            !Array.isArray(data.results) ||
            !data.results.length
        ) {
            throw Error(
                data.message || 'No new matches. Try changing another preference.'
            );
        }

        state.questionAnswers = {
            ...state.questionAnswers,

            ...Object.fromEntries(
                Object.entries(payload).filter(([k, v]) =>
                    [
                        'purpose',
                        'duration',
                        'travel_month',
                        'landscape',
                        'region',
                        'climate',
                        'companions',
                        'pace',
                        'attraction',
                        'radius_km'
                    ].includes(k) && v !== undefined
                )
            )
        };

        renderResults(data);

        resultsSection.scrollIntoView({
            behavior: 'smooth',
            block: 'start'
        });

        status.textContent =
            `Updated: ${data.results.length} recommendations generated.`;

        document.querySelectorAll('#refine-fields select').forEach(el => {
            el.value = '';
        });

    } catch (e) {
        status.textContent = e.message || 'Could not refresh recommendations.';

    } finally {
        btn.disabled = false;
        btn.innerHTML = 'Generate new recommendations <b>→</b>';
    }
});


// Property images
// Actual property images are used first.
// If an image is not available, a destination-based image is selected.
const PHOTO = {
    goa: '/static/images/goa_resort.webp',
    ooty: '/static/images/ooty_hill_hotel.webp',
    ujjain: '/static/images/ujjain_guesthouse.webp',
    room: '/static/images/indian_hotel_room.webp'
};


// Fallback images for different destinations
const FALLBACK_POOLS = {
    goa: Array.from(
        { length: 10 },
        (_, i) => `/static/images/fallback/goa/goa_${i + 1}.webp`
    ),

    ooty: Array.from(
        { length: 10 },
        (_, i) => `/static/images/fallback/ooty/ooty_${i + 1}.webp`
    ),

    ujjain: Array.from(
        { length: 10 },
        (_, i) => `/static/images/fallback/ujjain/ujjain_${i + 1}.webp`
    ),

    room: Array.from(
        { length: 10 },
        (_, i) => `/static/images/fallback/general/general_${i + 1}.webp`
    )
};


// Images for specific destinations
const PLACE_IMAGES = {
    jaipur: '/static/images/fallback/jaipur/jaipur_1.webp',
    kochi: '/static/images/fallback/kerala/kerala_1.webp',
    shillong: '/static/images/fallback/meghalaya/meghalaya_1.webp',
    cochin: '/static/images/fallback/kerala/kerala_1.webp',
    shillong: '/static/images/fallback/meghalaya/meghalaya_1.webp',
    srinagar: '/static/images/fallback/general/general_7.webp',
    jaisalmer: '/static/images/fallback/general/general_4.webp',
    meghalaya: '/static/images/fallback/general/general_5.webp',
    shimla: '/static/images/fallback/general/general_6.webp',
    varanasi: '/static/images/fallback/general/general_7.webp',
    kerala: '/static/images/fallback/general/general_9.webp',
    rishikesh: '/static/images/fallback/general/general_10.webp',
    manali: '/static/images/fallback/general/general_1.webp'
};


// Check whether an image URL is valid
function validImageUrl(value) {
    return typeof value === 'string' && /^https?:\/\//i.test(value.trim());
}


// Select the correct image collection for a destination
function cityImagePool(city) {
    const c = String(city || '').toLowerCase();

    if (c.includes('goa')) {
        return FALLBACK_POOLS.goa;
    }

    if (c.includes('ooty') || c.includes('munnar')) {
        return FALLBACK_POOLS.ooty;
    }

    if (
        c.includes('ujjain') ||
        c.includes('ayodhya') ||
        c.includes('haridwar')
    ) {
        return FALLBACK_POOLS.ujjain;
    }

    for (const [key, url] of Object.entries(PLACE_IMAGES)) {
        if (c.includes(key)) {
            return [url];
        }
    }

    if (c.includes('shimla')) {
        return [PLACE_IMAGES.shimla];
    }

    if (c.includes('manali')) {
        return [PLACE_IMAGES.manali];
    }

    return FALLBACK_POOLS.room;
}


// Shuffle image order
function shuffle(items) {
    const a = [...items];

    for (let i = a.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));

        [a[i], a[j]] = [a[j], a[i]];
    }

    return a;
}


// Assign different fallback images to stays
function assignFallbackImages(stays) {
    const groups = new Map();

    stays.forEach(s => {
        if (validImageUrl(s.image_url)) {
            return;
        }

        const key = String(s.city || '').toLowerCase();

        if (!groups.has(key)) {
            groups.set(key, []);
        }

        groups.get(key).push(s);
    });

    groups.forEach(group => {
        const pool = shuffle(cityImagePool(group[0]?.city));

        group.forEach((stay, i) => {
            stay._fallback_image = pool[i % pool.length];
        });
    });
}


// Get an image for one stay
function imageForStay(s) {
    return cityImagePool(s.city)[0];
}


// Get an image for a destination
function imageForDestination(city) {
    return cityImagePool(city)[0];
}


// Display the map with recommended stays
function renderMap(stays, target) {
    const valid = stays.filter(
        s => num(s.latitude) !== null && num(s.longitude) !== null
    );

    if (!valid.length) {
        hideMap();
        return;
    }

    $('map-wrap').classList.remove('hidden');

    if (!window.L) {
        return;
    }

    if (state.map) {
        state.map.remove();
        state.map = null;
    }

    state.map = L.map('results-map');

    L.tileLayer(
        'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
        {
            maxZoom: 19,
            attribution: '&copy; OpenStreetMap contributors'
        }
    ).addTo(state.map);

    const pts = [];

    valid.forEach(s => {
        const p = [
            Number(s.latitude),
            Number(s.longitude)
        ];

        pts.push(p);

        L.marker(p)
            .addTo(state.map)
            .bindPopup(`
                <strong>${esc(s.property_name)}</strong>
                <br>
                ${esc(
                    s.distance_km != null
                        ? Number(s.distance_km).toFixed(2) + ' km from selected place'
                        : s.city
                )}
            `);
    });

    if (
        target &&
        num(target.latitude) !== null &&
        num(target.longitude) !== null
    ) {
        const p = [
            Number(target.latitude),
            Number(target.longitude)
        ];

        pts.push(p);

        L.marker(p, {
            title: target.name
        })
            .addTo(state.map)
            .bindPopup(`
                <strong>${esc(target.name)}</strong>
                <br>
                Selected nearby place
            `);
    }

    state.map.fitBounds(pts, {
        padding: [25, 25],
        maxZoom: 14
    });
}


// Hide and remove the map
function hideMap() {
    $('map-wrap').classList.add('hidden');

    if (state.map) {
        state.map.remove();
        state.map = null;
    }
}


// Convert property type into readable text
function formatPropertyType(value) {
    const raw = String(value ?? '').trim();

    if (!raw) {
        return 'Accommodation';
    }

    if (/^\d+$/.test(raw)) {
        return `Property type #${raw}`;
    }

    const key = raw.toLowerCase().replace(/[ _-]+/g, ' ');

    const labels = {
        'guest house': 'Guest House',
        'bed and breakfast': 'Bed & Breakfast',
        'holiday home': 'Holiday Home',
        'camping': 'Camping'
    };

    return labels[key] ||
        raw.replace(/[_-]+/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
}


// Convert values into numbers
function num(v) {
    if (v === null || v === undefined || v === '') {
        return null;
    }

    const n = Number(v);

    return Number.isFinite(n) ? n : null;
}


// Convert text into title case
function titleCase(s) {
    return String(s).replace(/\b\w/g, c => c.toUpperCase());
}


// Shorten long text
function truncate(s, n) {
    s = String(s);

    return s.length > n
        ? s.slice(0, n).trim() + '…'
        : s;
}


// Check and clean URLs
function safeUrl(v) {
    try {
        const u = new URL(v);

        return ['http:', 'https:'].includes(u.protocol)
            ? u.href
            : '';

    } catch {
        return '';
    }
}


// Escape special HTML characters
function esc(s) {
    return String(s ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[c]));
}


// Escape HTML attributes
function attr(s) {
    return esc(s);
}


// Display an error message
function showError(s) {
    errorBox.textContent = s;
    errorBox.classList.remove('hidden');
}


// Clear the error message
function clearError() {
    errorBox.textContent = '';
    errorBox.classList.add('hidden');
}


// V11 editorial interactions:
// Reveal-on-scroll, navbar polish and destination shortcuts.
(function roamlyEditorialEnhancements() {
    const nav = document.querySelector('.topbar');

    const updateNav = () => {
        if (nav) {
            nav.classList.toggle('scrolled', window.scrollY > 18);
        }
    };

    updateNav();

    window.addEventListener('scroll', updateNav, {
        passive: true
    });

    const revealTargets = document.querySelectorAll(
        '.discover-section,.destination-tile,.planner-intro-band,.mode-grid,.panel,.travel-story,.stay-showcase,.premium-how,.final-invite'
    );

    revealTargets.forEach(el => {
        el.classList.add('reveal-on-scroll');
    });

    if ('IntersectionObserver' in window) {
        const observer = new IntersectionObserver(
            entries => entries.forEach(entry => {
                if (entry.isIntersecting) {
                    entry.target.classList.add('is-visible');
                    observer.unobserve(entry.target);
                }
            }),
            {
                threshold: 0.12,
                rootMargin: '0px 0px -35px 0px'
            }
        );

        revealTargets.forEach(el => {
            observer.observe(el);
        });

    } else {
        revealTargets.forEach(el => {
            el.classList.add('is-visible');
        });
    }

    document.querySelectorAll('.destination-tile[data-destination]').forEach(tile => {
        tile.addEventListener('click', () => {
            const city = tile.dataset.destination;
            const input = document.getElementById('city-input');

            if (input) {
                const firstMode = document.querySelector(
                    '.mode-card[data-mode="destination_to_stay"]'
                );

                if (firstMode && !firstMode.classList.contains('active')) {
                    firstMode.click();
                }

                // Use the destination target, not the broader state/region label.
                state.selectedCity = null;

                input.value = city;

                input.dispatchEvent(
                    new Event('input', {
                        bubbles: true
                    })
                );

                document.getElementById('planner')?.scrollIntoView({
                    behavior: 'smooth'
                });
            }
        });
    });
})();