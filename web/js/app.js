const TOKEN_KEY = "seatdesk_token";

const loginForm = document.getElementById("login-form");
const emailInput = document.getElementById("email");
const passwordInput = document.getElementById("password");

const searchForm = document.getElementById("search-form");
const originInput = document.getElementById("origin");
const destinationInput = document.getElementById("destination");
const maxFareInput = document.getElementById("max-fare");

const messageEl = document.getElementById("message");
const tripListEl = document.getElementById("trip-list");

function getSearchParams() {
    return {
        origin: originInput.value.trim(),
        destination: destinationInput.value.trim(),
        max_fare: maxFareInput.value.trim(),
    };
}

function renderTrips(items) {
    tripListEl.replaceChildren();
    if (!items || items.length === 0) {
        const emptyEl = document.createElement("p");
        emptyEl.className = "empty";
        emptyEl.textContent = "No trips found";
        tripListEl.appendChild(emptyEl);
        return;
    }

    for (const trip of items) {
        const card = document.createElement("article");
        card.className = "trip-card";

        const title = document.createElement("h3");
        title.textContent = `${trip.origin} to ${trip.destination}`;
        card.appendChild(title);

        const opLine = document.createElement("p");
        opLine.textContent = `${trip.operator} - ${trip.bus_type}`;
        card.appendChild(opLine);

        const depLine = document.createElement("p");
        depLine.textContent = trip.departure_at;
        card.appendChild(depLine);

        const fareLine = document.createElement("p");
        fareLine.textContent = `INR ${trip.fare_inr}`;
        card.appendChild(fareLine);

        const seatsLine = document.createElement("p");
        seatsLine.textContent = `${trip.seats_left} seats left`;
        card.appendChild(seatsLine);

        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "book-btn";
        btn.setAttribute("data-trip-id", String(trip.id));
        btn.textContent = "Hold Seat";
        card.appendChild(btn);

        tripListEl.appendChild(card);
    }
}

function loadTrips(updateMessage) {
    const params = getSearchParams();
    fetchTrips(params)
        .then((data) => {
            renderTrips(data.items);
            if (updateMessage) {
                messageEl.textContent = `${data.total} trips found`;
            }
        })
        .catch(() => {
            messageEl.textContent = "Could not reach SeatDesk";
        });
}

searchForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const maxFare = maxFareInput.value.trim();
    if (maxFare !== "" && !/^[1-9]\d*$/.test(maxFare)) {
        messageEl.textContent = "Max fare must be a positive whole number";
        return;
    }
    loadTrips(true);
});

loginForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const email = emailInput.value.trim();
    const password = passwordInput.value;

    loginUser(email, password)
        .then((result) => {
            if (result.status === 200) {
                localStorage.setItem(TOKEN_KEY, result.data.access_token);
                messageEl.textContent = `Logged in as ${email}`;
            } else {
                messageEl.textContent = result.data.detail || "Login failed";
            }
        })
        .catch(() => {
            messageEl.textContent = "Could not reach SeatDesk";
        });
});

tripListEl.addEventListener("click", (event) => {
    if (!event.target.classList.contains("book-btn")) {
        return;
    }
    const token = localStorage.getItem(TOKEN_KEY);
    if (!token) {
        messageEl.textContent = "Please log in first";
        return;
    }

    const tripId = Number(event.target.getAttribute("data-trip-id"));
    createBooking(tripId, 1, token)
        .then((result) => {
            if (result.status === 201) {
                messageEl.textContent = `Seat held: booking #${result.data.id}, INR ${result.data.amount_inr}`;
                loadTrips(false);
            } else if (typeof result.data.detail === "string") {
                messageEl.textContent = result.data.detail;
            }
        })
        .catch(() => {
            messageEl.textContent = "Could not reach SeatDesk";
        });
});

loadTrips(true);
