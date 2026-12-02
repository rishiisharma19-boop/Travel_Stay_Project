// Show the full information for a stay, destination or complete-trip result.
(function showStayDetails() {
    "use strict";

    const content = document.getElementById("stay-detail-content");
    const savedDetails = sessionStorage.getItem("roamlySelectedDetail");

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

    function bookingSearch(stay) {
        const searchText = `${stay.property_name || "Accommodation"} ${stay.city || ""}`;
        return `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(searchText)}`;
    }

    function stayCard(stay) {
        const imageUrl = stay.image_url
            || stay._fallback_image
            || "/static/images/indian_hotel_room.webp";

        const location = [stay.city, stay.state, stay.country]
            .filter(Boolean)
            .join(", ");

        const rating = stay.review_rating
            ? `<span>★ ${escapeHtml(stay.review_rating)} rating</span>`
            : "";

        const hotelStars = stay.hotel_stars
            ? `<span>${escapeHtml(stay.hotel_stars)} star property</span>`
            : "";

        const propertyType = stay.property_type
            ? `<span>${escapeHtml(stay.property_type)}</span>`
            : "";

        return `
            <article class="stay-detail-card">
                <div class="stay-detail-image"
                     style="background-image: url('${escapeHtml(imageUrl)}')">
                </div>

                <div class="stay-detail-copy">
                    <span class="eyebrow">MATCHED ACCOMMODATION</span>
                    <h2>${escapeHtml(stay.property_name || "Accommodation")}</h2>
                    <p>${escapeHtml(location)}</p>
                    <p>${escapeHtml(stay.hotel_description || stay.address || "Property information available in the dataset.")}</p>

                    <div class="journey-tags">
                        ${rating}
                        ${hotelStars}
                        ${propertyType}
                    </div>

                    <a class="booking-cta"
                       href="${bookingSearch(stay)}"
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

    function showEmptyMessage() {
        content.innerHTML = `
            <section class="detail-empty">
                <h1>No stay selected</h1>
                <p>Return to your matches and open a recommendation.</p>
                <a class="journey-open" href="/results">Back to matches</a>
            </section>
        `;
    }

    function showTripDetails(trip) {
        const destination = trip.destination || {};
        const stays = trip.recommended_stays || [];
        const location = [destination.state, destination.country]
            .filter(Boolean)
            .join(", ");

        const stayCards = stays.length
            ? stays.map(stayCard).join("")
            : "<p>No accommodation matches were returned for this destination.</p>";

        content.innerHTML = `
            <div class="detail-hero">
                <span class="eyebrow">YOUR COMPLETE TRIP IDEA</span>
                <h1>${escapeHtml(destination.city || "Destination")}</h1>
                <p>${escapeHtml(location)}</p>
                <p>
                    Here are the stays matched to this destination.
                    Open each property on Booking.com to verify current details.
                </p>
            </div>

            <div class="detail-stays">${stayCards}</div>
        `;
    }

    function showStayDetails(stay) {
        const location = [stay.city, stay.state, stay.country]
            .filter(Boolean)
            .join(", ");

        content.innerHTML = `
            <div class="detail-hero">
                <span class="eyebrow">YOUR STAY MATCH</span>
                <h1>${escapeHtml(stay.property_name || "Accommodation")}</h1>
                <p>${escapeHtml(location)}</p>
            </div>

            ${stayCard(stay)}
        `;
    }

    function showDestinationDetails(destination) {
        const city = destination.city || "Destination";
        const location = [destination.state, destination.country]
            .filter(Boolean)
            .join(", ");

        content.innerHTML = `
            <div class="detail-hero">
                <span class="eyebrow">DESTINATION DISCOVERY</span>
                <h1>${escapeHtml(city)}</h1>
                <p>${escapeHtml(location)}</p>
                <p>
                    ${escapeHtml(destination.matching_stays || 0)} matching properties
                    are represented in the current dataset. Return to the planner
                    to create a destination-specific stay search.
                </p>
                <a class="booking-cta" href="/">
                    Plan a stay in ${escapeHtml(city)} →
                </a>
            </div>
        `;
    }

    const details = savedDetails ? JSON.parse(savedDetails) : null;

    if (!details) {
        showEmptyMessage();
        return;
    }

    if (details.kind === "trip") {
        showTripDetails(details.item);
    } else if (details.kind === "stay") {
        showStayDetails(details.item);
    } else {
        showDestinationDetails(details.item);
    }
})();
