/* Roamly results page.
   This file reads the recommendations saved by the planner and builds
   one card for each result. */

(() => {
    "use strict";

    const resultsContainer = document.getElementById("journey-results");
    const subtitle = document.getElementById("journey-subtitle");
    const emptyMessage = document.getElementById("journey-empty");

    // Escape text before placing database values inside HTML.
    function escapeHtml(value) {
        const text = String(value ?? "");
        const replacements = {
            "&": "&amp;",
            "<": "&lt;",
            ">": "&gt;",
            '"': "&quot;",
            "'": "&#39;"
        };

        return text.replace(/[&<>"']/g, character => replacements[character]);
    }

    function titleCase(value) {
        return String(value || "").replace(/\b\w/g, character => character.toUpperCase());
    }

    // Choose a local fallback image when a property has no image of its own.
    function getDestinationImage(city) {
        const cityName = String(city || "").toLowerCase();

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

        const folder = imageFolders[cityName] || "general";
        return `/static/images/fallback/${folder}/${folder}_1.webp`;
    }

    function openDetails(details) {
        sessionStorage.setItem("roamlySelectedDetail", JSON.stringify(details));
        window.location.href = "/stay-details";
    }

    function getBookingSearchUrl(stay) {
        const searchText = `${stay.property_name || "Accommodation"} ${stay.city || ""}`;
        return `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(searchText)}`;
    }

    function showEmptyMessage() {
        if (emptyMessage) {
            emptyMessage.hidden = false;
        }
    }

    // The planner stores its API response before opening this page.
    let resultData;

    try {
        resultData = JSON.parse(sessionStorage.getItem("roamlyLatestResults") || "null");
    } catch (error) {
        console.error("Could not read saved recommendations:", error);
        showEmptyMessage();
        return;
    }

    if (!resultData || !Array.isArray(resultData.results) || !resultsContainer) {
        showEmptyMessage();
        return;
    }

    const results = resultData.results;
    const mode = resultData.mode;

    if (subtitle) {
        const resultWord = results.length === 1 ? "match" : "matches";
        let searchType = "destination";

        if (mode === "complete_trip") {
            searchType = "complete-trip";
        } else if (mode === "stay_to_destination") {
            searchType = "stay preference";
        }

        subtitle.textContent =
            `${results.length} thoughtful ${resultWord} based on your ${searchType} choices.`;
    }

    // Build one recommendation card at a time.
    results.forEach((result, index) => {
        const isStayResult = mode === "destination_to_stay";
        const isCompleteTrip = mode === "complete_trip";

        const destination = isCompleteTrip ? (result.destination || {}) : result;
        const city = titleCase(destination.city || result.city || "Your destination");
        const suggestedStays = isCompleteTrip ? (result.recommended_stays || []) : [];

        let matchScore;
        if (isCompleteTrip) {
            matchScore = destination.match_score;
        } else if (isStayResult) {
            matchScore = result.recommendation_score;
        } else {
            matchScore = result.match_score;
        }

        const imageUrl = isStayResult
            ? (result.image_url || result._fallback_image || getDestinationImage(city))
            : getDestinationImage(city);

        const description = isStayResult
            ? (result.hotel_description || result.address || "A stay option selected around your preferences.")
            : `Explore ${city} with recommendations shaped around your travel style.`;

        const cardTitle = isStayResult
            ? (result.property_name || "Accommodation")
            : city;

        let resultDetails;
        if (isCompleteTrip) {
            const stayWord = suggestedStays.length === 1 ? "stay" : "stays";
            resultDetails = `${suggestedStays.length} suggested ${stayWord}`;
        } else if (isStayResult) {
            resultDetails = [result.city, result.state, result.country].filter(Boolean).join(", ");
        } else {
            resultDetails = `${result.matching_stays || 0} matching properties`;
        }

        const scoreLabel = isCompleteTrip ? "Trip fit" : "Match";
        const scoreTag = matchScore != null
            ? `<span>${scoreLabel} · ${Math.round(Number(matchScore) * 100)}%</span>`
            : "";

        const ratingTag = isStayResult && result.review_rating
            ? `<span>★ ${escapeHtml(result.review_rating)} rating</span>`
            : "";

        let stayPreview = "";
        if (isCompleteTrip && suggestedStays.length > 0) {
            const previewItems = suggestedStays.slice(0, 2).map(stay => {
                return `<span>⌂ ${escapeHtml(stay.property_name || "Suggested stay")}</span>`;
            });
            stayPreview = `<div class="journey-stay-preview">${previewItems.join("")}</div>`;
        }

        const categoryLabel = isCompleteTrip
            ? "COMPLETE TRIP"
            : isStayResult
                ? "STAY MATCH"
                : "DESTINATION IDEA";

        const locationLabel = isStayResult
            ? [result.city, result.state].filter(Boolean).join(", ")
            : (destination.state || "INDIA");

        const actionLabel = isCompleteTrip
            ? "Explore stays & trip details"
            : isStayResult
                ? "View stay details"
                : "Explore destination details";

        const card = document.createElement("article");
        card.className = "journey-card";

        card.innerHTML = `
            <div class="journey-image" style="background-image: url('${escapeHtml(imageUrl)}')">
                <span>${categoryLabel}</span>
                <b>${String(index + 1).padStart(2, "0")}</b>
            </div>

            <div class="journey-card-body">
                <small>${escapeHtml(locationLabel)}</small>
                <h2>${escapeHtml(cardTitle)}</h2>

                <div class="journey-description-wrap">
                    <p class="journey-description">${escapeHtml(description)}</p>
                    <button class="journey-description-toggle" type="button" aria-expanded="false">
                        View more ＋
                    </button>
                    <div class="journey-full-description" hidden>${escapeHtml(description)}</div>
                </div>

                <div class="journey-tags">
                    <span>${escapeHtml(resultDetails)}</span>
                    ${scoreTag}
                    ${ratingTag}
                </div>

                ${stayPreview}

                <button class="journey-open" type="button">
                    ${actionLabel} <span>↗</span>
                </button>

                <small class="double-hint">Tip: double-click / double-tap this card to open details</small>
            </div>
        `;

        const detailPayload = isCompleteTrip
            ? { kind: "trip", item: result }
            : { kind: isStayResult ? "stay" : "destination", item: result };

        // Expand or collapse the description without opening the detail page.
        const descriptionButton = card.querySelector(".journey-description-toggle");
        const fullDescription = card.querySelector(".journey-full-description");

        descriptionButton.addEventListener("click", () => {
            const shouldOpen = fullDescription.hidden;

            fullDescription.hidden = !shouldOpen;
            descriptionButton.setAttribute("aria-expanded", String(shouldOpen));
            descriptionButton.textContent = shouldOpen ? "View less −" : "View more ＋";
        });

        card.querySelector(".journey-open").addEventListener("click", () => {
            openDetails(detailPayload);
        });

        // Double-click support for mouse users.
        card.addEventListener("dblclick", () => openDetails(detailPayload));

        // Double-tap support for touchscreens.
        let lastTapTime = 0;

        card.addEventListener("touchend", () => {
            const currentTime = Date.now();

            if (lastTapTime && currentTime - lastTapTime < 360) {
                openDetails(detailPayload);
                lastTapTime = 0;
            } else {
                lastTapTime = currentTime;
            }
        }, { passive: true });

        resultsContainer.appendChild(card);
    });
})();
