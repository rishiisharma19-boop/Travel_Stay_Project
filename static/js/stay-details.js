(() => {
    'use strict';

    // Get the main container and selected stay details
    const root = document.getElementById('stay-detail-content');
    const raw = sessionStorage.getItem('roamlySelectedDetail');

    // Escape special HTML characters
    const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;'
    }[c]));

    // Convert saved data into a JavaScript object
    const data = raw ? JSON.parse(raw) : null;

    // Check if a stay was selected
    if (!data) {
        root.innerHTML = `
            <section class="detail-empty">
                <h1>No stay selected</h1>

                <p>
                    Return to your matches and open a recommendation.
                </p>

                <a class="journey-open" href="/results">
                    Back to matches
                </a>
            </section>
        `;

        return;
    }

    // Create a Booking.com search link for a property
    const booking = s => {
        return `https://www.booking.com/searchresults.html?ss=${encodeURIComponent(
            (s.property_name || 'Accommodation') + ' ' + (s.city || '')
        )}`;
    };


    // Create the HTML card for one accommodation
    function stay(s) {
        const image = s.image_url ||
            s._fallback_image ||
            '/static/images/indian_hotel_room.webp';

        return `
            <article class="stay-detail-card">

                <div class="stay-detail-image"
                    style="background-image:url('${esc(image)}')">
                </div>

                <div class="stay-detail-copy">

                    <span class="eyebrow">
                        MATCHED ACCOMMODATION
                    </span>

                    <h2>
                        ${esc(s.property_name || 'Accommodation')}
                    </h2>

                    <p>
                        ${esc([s.city, s.state, s.country].filter(Boolean).join(', '))}
                    </p>

                    <p>
                        ${esc(
                            s.hotel_description ||
                            s.address ||
                            'Property information available in the dataset.'
                        )}
                    </p>

                    <div class="journey-tags">

                        ${s.review_rating
                            ? `<span>★ ${esc(s.review_rating)} rating</span>`
                            : ''}

                        ${s.hotel_stars
                            ? `<span>${esc(s.hotel_stars)} star property</span>`
                            : ''}

                        ${s.property_type
                            ? `<span>${esc(s.property_type)}</span>`
                            : ''}

                    </div>

                    <a class="booking-cta"
                        href="${booking(s)}"
                        target="_blank"
                        rel="noopener noreferrer">

                        Check this stay on Booking.com ↗
                    </a>

                    <p class="detail-caveat">
                        Booking.com opens a search for this property and location.
                        Confirm the exact listing, current price and availability
                        on Booking.com.
                    </p>

                </div>
            </article>
        `;
    }


    // CASE 1: User selected a complete trip
    if (data.kind === 'trip') {

        const d = data.item.destination || {};
        const stays = data.item.recommended_stays || [];

        root.innerHTML = `
            <div class="detail-hero">

                <span class="eyebrow">
                    YOUR COMPLETE TRIP IDEA
                </span>

                <h1>
                    ${esc(d.city || 'Destination')}
                </h1>

                <p>
                    ${esc([d.state, d.country].filter(Boolean).join(', '))}
                </p>

                <p>
                    Here are the stays matched to this destination.
                    Open each property on Booking.com to verify current details.
                </p>

            </div>

            <div class="detail-stays">

                ${stays.length
                    ? stays.map(stay).join('')
                    : '<p>No accommodation matches were returned for this destination.</p>'}

            </div>
        `;
    }


    // CASE 2: User selected one particular stay
    else if (data.kind === 'stay') {

        root.innerHTML = `
            <div class="detail-hero">

                <span class="eyebrow">
                    YOUR STAY MATCH
                </span>

                <h1>
                    ${esc(data.item.property_name || 'Accommodation')}
                </h1>

                <p>
                    ${esc([
                        data.item.city,
                        data.item.state,
                        data.item.country
                    ].filter(Boolean).join(', '))}
                </p>

            </div>

            ${stay(data.item)}
        `;
    }


    // CASE 3: User selected a destination
    else {

        const d = data.item;

        root.innerHTML = `
            <div class="detail-hero">

                <span class="eyebrow">
                    DESTINATION DISCOVERY
                </span>

                <h1>
                    ${esc(d.city || 'Destination')}
                </h1>

                <p>
                    ${esc([d.state, d.country].filter(Boolean).join(', '))}
                </p>

                <p>
                    ${esc(d.matching_stays || 0)} matching properties
                    are represented in the current dataset.

                    Return to the planner to create a destination-specific
                    stay search.
                </p>

                <a class="booking-cta" href="/">
                    Plan a stay in ${esc(d.city || 'this destination')} →
                </a>

            </div>
        `;
    }

})();