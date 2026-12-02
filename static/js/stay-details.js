/* Roamly stay details page.
   The selected recommendation is read from sessionStorage. */

(() => {
    "use strict";

    const detailsContainer = document.getElementById("stay-detail-content");
    const savedDetails = sessionStorage.getItem("roamlySelectedDetail");

    // Keep database text safe when it is added to the page.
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

    function getBookingSearchUrl(stay) {
        const searchText = `${stay.property_name || "Accommodation"} ${stay.city || ""}`;
        return `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(searchText)}`;
    }

    function renderStayCard(stay) {
        const imageUrl = stay.image_url
            || stay._fallback_image
            || "/static/images/indian_hotel_room.webp";

        const location = [stay.city, stay.state, stay.country]
            .filter(Boolean)
            .join(", ");

        const description = stay.hotel_description
            || stay.address
            || "Property information available in the dataset.";

        const ratingTag = stay.review_rating
            ? `<span>★ ${escapeHtml(stay.review_rating)} rating</span>`
            : "";

        const starsTag = stay.hotel_stars
            ? `<span>${escapeHtml(stay.hotel_stars)} star property</span>`
            : "";

        const typeTag = stay.property_type
            ? `<span>${escapeHtml(stay.property_type)}</span>`
            : "";

        return `
            <article class="stay-detail-card">
                <div class="stay-detail-image" style="background-image: url('${escapeHtml(imageUrl)}')"></div>

                <div class="stay-detail-copy">
                    <span class="eyebrow">MATCHED ACCOMMODATION</span>
                    <h2>${escapeHtml(stay.property_name || "Accommodation")}</h2>
                    <p>${escapeHtml(location)}</p>
                    <p>${escapeHtml(description)}</p>

                    <div class="journey-tags">
                        ${ratingTag}
                        ${starsTag}
                        ${typeTag}
                    </div>

                    <a class="booking-cta"
                       href="${getBookingSearchUrl(stay)}"
                       target="_blank"
                       rel="noopener noreferrer">
                        Check this stay on Booking.com ↗
                    </a>

                    <p class="detail-caveat">
                        Booking.com opens a search for this property and location.
                        Confirm the exact listing, current price and availability on Booking.com.
                    </p>
                </div>
            </article>
        `;
    }

    function showNoSelectionMessage() {
        detailsContainer.innerHTML = `
            <section class="detail-empty">
                <h1>No stay selected</h1>
                <p>Return to your matches and open a recommendation.</p>
                <a class="journey-open" href="/results">Back to matches</a>
            </section>
        `;
    }

    if (!detailsContainer) {
        return;
    }

    if (!savedDetails) {
        showNoSelectionMessage();
        return;
    }

    let selectedDetails;

    try {
        selectedDetails = JSON.parse(savedDetails);
    } catch (error) {
        console.error("Could not read the selected recommendation:", error);
        showNoSelectionMessage();
        return;
    }

    if (!selectedDetails || !selectedDetails.item) {
        showNoSelectionMessage();
        return;
    }

    // A complete-trip result can contain multiple suggested stays.
    if (selectedDetails.kind === "trip") {
        const destination = selectedDetails.item.destination || {};
        const suggestedStays = selectedDetails.item.recommended_stays || [];
        const cityName = destination.city || "Destination";
        const location = [destination.state, destination.country]
            .filter(Boolean)
            .join(", ");

        const stayCards = suggestedStays.length
            ? suggestedStays.map(renderStayCard).join("")
            : "<p>No accommodation matches were returned for this destination.</p>";

        detailsContainer.innerHTML = `
            <div class="detail-hero">
                <span class="eyebrow">YOUR COMPLETE TRIP IDEA</span>
                <h1>${escapeHtml(cityName)}</h1>
                <p>${escapeHtml(location)}</p>
                <p>
                    Here are the stays matched to this destination.
                    Open each property on Booking.com to verify current details.
                </p>
            </div>

            <div class="detail-stays">
                ${stayCards}
            </div>
        `;

        return;
    }

    // Show one recommended property.
    if (selectedDetails.kind === "stay") {
        const stay = selectedDetails.item;
        const location = [stay.city, stay.state, stay.country]
            .filter(Boolean)
            .join(", ");

        detailsContainer.innerHTML = `
            <div class="detail-hero">
                <span class="eyebrow">YOUR STAY MATCH</span>
                <h1>${escapeHtml(stay.property_name || "Accommodation")}</h1>
                <p>${escapeHtml(location)}</p>
            </div>

            ${renderStayCard(stay)}
        `;

        return;
    }

    // Destination-only results do not contain one selected property.
    const destination = selectedDetails.item;
    const destinationName = destination.city || "Destination";
    const location = [destination.state, destination.country]
        .filter(Boolean)
        .join(", ");

    detailsContainer.innerHTML = `
        <div class="detail-hero">
            <span class="eyebrow">DESTINATION DISCOVERY</span>
            <h1>${escapeHtml(destinationName)}</h1>
            <p>${escapeHtml(location)}</p>
            <p>
                ${escapeHtml(destination.matching_stays || 0)} matching properties
                are represented in the current dataset. Return to the planner
                to create a destination-specific stay search.
            </p>
            <a class="booking-cta" href="/">
                Plan a stay in ${escapeHtml(destinationName)} →
            </a>
        </div>
    `;
})();
