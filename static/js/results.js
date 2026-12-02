// Build the recommendation cards shown on the secondary results page.
(function showJourneyResults() {
    "use strict";

    const resultsContainer = document.getElementById("journey-results");
    const subtitle = document.getElementById("journey-subtitle");

    function escapeHtml(value) {
        return String(value ?? "").replace(/[&<>"']/g, function (character) {
            const entities = {
                "&": "&amp;",
                "<": "&lt;",
                ">": "&gt;",
                '"': "&quot;",
                "'": "&#39;"
            };

            return entities[character];
        });
    }

    function titleCase(value) {
        return String(value || "").replace(/\b\w/g, function (letter) {
            return letter.toUpperCase();
        });
    }

    function imageForDestination(city) {
        const cityKey = String(city || "").toLowerCase();
        const imageFolders = {
            goa: "goa",
            ooty: "ooty",
            manali: "manali",
            shimla: "shimla",
            jaipur: "jaipur",
            kerala: "kerala",
            meghalaya: "meghalaya",
            jaisalmer: "jaisalmer",
            varanasi: "varanasi",
            rishikesh: "rishikesh",
            ujjain: "ujjain"
        };

        const folder = imageFolders[cityKey] || "general";
        return `/static/images/fallback/${folder}/${folder}_1.webp`;
    }

    function bookingSearch(stay) {
        const searchText = `${stay.property_name || "Accommodation"} ${stay.city || ""}`;
        return `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(searchText)}`;
    }

    function openDetails(details) {
        sessionStorage.setItem("roamlySelectedDetail", JSON.stringify(details));
        window.location.href = "/stay-details";
    }

    function makeDescriptionToggle(card) {
        const toggleButton = card.querySelector(".journey-description-toggle");
        const fullDescription = card.querySelector(".journey-full-description");

        toggleButton.addEventListener("click", function () {
            const shouldOpen = fullDescription.hidden;
            fullDescription.hidden = !shouldOpen;
            toggleButton.setAttribute("aria-expanded", String(shouldOpen));
            toggleButton.textContent = shouldOpen ? "View less −" : "View more ＋";
        });
    }

    function makeResultCard(item, index, mode) {
        const isStay = mode === "destination_to_stay";
        const isTrip = mode === "complete_trip";
        const destination = isTrip ? (item.destination || {}) : item;
        const city = titleCase(destination.city || item.city || "Your destination");
        const suggestedStays = isTrip ? (item.recommended_stays || []) : [];

        const matchScore = isTrip
            ? destination.match_score
            : isStay
                ? item.recommendation_score
                : item.match_score;

        const imageUrl = isStay
            ? (item.image_url || item._fallback_image || imageForDestination(city))
            : imageForDestination(city);

        const description = isStay
            ? (item.hotel_description || item.address || "A stay selected around your preferences.")
            : `Explore ${city} with recommendations shaped around your travel style.`;

        const title = isStay ? (item.property_name || "Accommodation") : city;
        const location = isStay
            ? [item.city, item.state, item.country].filter(Boolean).join(", ")
            : (destination.state || "INDIA");

        const detailText = isTrip
            ? `${suggestedStays.length} suggested stay${suggestedStays.length === 1 ? "" : "s"}`
            : isStay
                ? location
                : `${item.matching_stays || 0} matching properties`;

        const card = document.createElement("article");
        card.className = "journey-card";

        card.innerHTML = `
            <div class="journey-image" style="background-image: url('${escapeHtml(imageUrl)}')">
                <span>${isTrip ? "COMPLETE TRIP" : isStay ? "STAY MATCH" : "DESTINATION IDEA"}</span>
                <b>${String(index + 1).padStart(2, "0")}</b>
            </div>

            <div class="journey-card-body">
                <small>${escapeHtml(location)}</small>
                <h2>${escapeHtml(title)}</h2>

                <div class="journey-description-wrap">
                    <p class="journey-description">${escapeHtml(description)}</p>
                    <button class="journey-description-toggle" type="button" aria-expanded="false">
                        View more ＋
                    </button>
                    <div class="journey-full-description" hidden>${escapeHtml(description)}</div>
                </div>

                <div class="journey-tags">
                    <span>${escapeHtml(detailText)}</span>
                    ${matchScore != null
                        ? `<span>${isTrip ? "Trip fit" : "Match"} · ${Math.round(Number(matchScore) * 100)}%</span>`
                        : ""}
                    ${isStay && item.review_rating
                        ? `<span>★ ${escapeHtml(item.review_rating)} rating</span>`
                        : ""}
                </div>

                ${isTrip && suggestedStays.length
                    ? `<div class="journey-stay-preview">
                        ${suggestedStays.slice(0, 2).map(function (stay) {
                            return `<span>⌂ ${escapeHtml(stay.property_name || "Suggested stay")}</span>`;
                        }).join("")}
                    </div>`
                    : ""}

                <button class="journey-open" type="button">
                    ${isTrip ? "Explore stays & trip details" : isStay ? "View stay details" : "Explore destination details"}
                    <span>↗</span>
                </button>
                <small class="double-hint">Tip: double-click or double-tap this card to open details</small>
            </div>
        `;

        const detailPayload = isTrip
            ? { kind: "trip", item: item }
            : { kind: isStay ? "stay" : "destination", item: item };

        makeDescriptionToggle(card);

        card.querySelector(".journey-open").addEventListener("click", function () {
            openDetails(detailPayload);
        });

        // Keep the optional double-click and double-tap shortcut from V15.
        card.addEventListener("dblclick", function () {
            openDetails(detailPayload);
        });

        let lastTapTime = 0;

        card.addEventListener("touchend", function () {
            const now = Date.now();

            if (lastTapTime && now - lastTapTime < 360) {
                openDetails(detailPayload);
                lastTapTime = 0;
                return;
            }

            lastTapTime = now;
        }, { passive: true });

        return card;
    }

    const savedResults = sessionStorage.getItem("roamlyLatestResults");
    const resultData = savedResults ? JSON.parse(savedResults) : null;

    if (!resultData || !Array.isArray(resultData.results)) {
        document.getElementById("journey-empty").hidden = false;
        return;
    }

    const resultCount = resultData.results.length;
    const resultWord = resultCount === 1 ? "match" : "matches";
    const selectedMode = resultData.mode;

    subtitle.textContent = `${resultCount} thoughtful ${resultWord} based on your ${selectedMode === "complete_trip"
        ? "complete-trip"
        : selectedMode === "stay_to_destination"
            ? "stay preference"
            : "destination"} choices.`;

    resultData.results.forEach(function (item, index) {
        const card = makeResultCard(item, index, selectedMode);
        resultsContainer.appendChild(card);
    });
})();
