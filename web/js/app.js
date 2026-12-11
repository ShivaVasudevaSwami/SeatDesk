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

function setMessage(text) {
  messageEl.textContent = text;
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

    const heading = document.createElement("h3");
    heading.textContent = trip.origin + " to " + trip.destination;
    card.appendChild(heading);

    const operatorP = document.createElement("p");
    operatorP.textContent = trip.operator + " - " + trip.bus_type;
    card.appendChild(operatorP);

    const departureP = document.createElement("p");
    departureP.textContent = trip.departure_at;
    card.appendChild(departureP);

    const fareP = document.createElement("p");
    fareP.textContent = "INR " + trip.fare_inr;
    card.appendChild(fareP);

    const seatsP = document.createElement("p");
    seatsP.textContent = trip.seats_left + " seats left";
    card.appendChild(seatsP);

    const bookBtn = document.createElement("button");
    bookBtn.type = "button";
    bookBtn.className = "book-btn";
    bookBtn.setAttribute("data-trip-id", String(trip.id));
    bookBtn.textContent = "Book Seat";
    card.appendChild(bookBtn);

    tripListEl.appendChild(card);
  }
}

function runSearch(updateMessage) {
  const origin = originInput.value.trim();
  const destination = destinationInput.value.trim();
  const maxFare = maxFareInput.value.trim();

  if (maxFare !== "" && !/^[1-9]\d*$/.test(maxFare)) {
    setMessage("Max fare must be a positive whole number");
    return Promise.resolve();
  }

  return fetchTrips(origin, destination, maxFare)
    .then((result) => {
      if (!result.ok) {
        if (updateMessage && result.data && typeof result.data.detail === "string") {
          setMessage(result.data.detail);
        }
        return;
      }
      renderTrips(result.data.items);
      if (updateMessage) {
        setMessage(result.data.total + " trips found");
      }
    })
    .catch(() => {
      setMessage("Could not reach SeatDesk");
    });
}

searchForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runSearch(true);
});

loginForm.addEventListener("submit", (event) => {
  event.preventDefault();
  const email = emailInput.value.trim();
  const password = passwordInput.value;

  loginUser(email, password)
    .then((result) => {
      if (result.ok && result.data && result.data.access_token) {
        localStorage.setItem(TOKEN_KEY, result.data.access_token);
        setMessage("Logged in as " + email);
      } else if (result.data && typeof result.data.detail === "string") {
        setMessage(result.data.detail);
      } else {
        setMessage("Login failed");
      }
    })
    .catch(() => {
      setMessage("Could not reach SeatDesk");
    });
});

tripListEl.addEventListener("click", (event) => {
  const target = event.target;
  if (!target || !target.classList || !target.classList.contains("book-btn")) {
    return;
  }

  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) {
    setMessage("Please log in first");
    return;
  }

  const tripId = Number(target.getAttribute("data-trip-id"));
  createBooking(tripId, 1, token)
    .then((result) => {
      if (result.status === 201 && result.data) {
        setMessage("Seat held: booking #" + result.data.id + ", INR " + result.data.amount_inr);
        return runSearch(false);
      }
      if (result.data && typeof result.data.detail === "string") {
        setMessage(result.data.detail);
      } else {
        setMessage("Booking failed");
      }
      return null;
    })
    .catch(() => {
      setMessage("Could not reach SeatDesk");
    });
});

document.addEventListener("DOMContentLoaded", () => {
  runSearch(true);
});
