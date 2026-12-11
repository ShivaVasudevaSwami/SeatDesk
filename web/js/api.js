const API_BASE = "http://127.0.0.1:8000";

function buildTripsUrl(origin, destination, maxFare) {
  const params = [];
  if (origin) {
    params.push("origin=" + encodeURIComponent(origin));
  }
  if (destination) {
    params.push("destination=" + encodeURIComponent(destination));
  }
  if (maxFare) {
    params.push("max_fare=" + encodeURIComponent(maxFare));
  }
  return API_BASE + "/trips" + (params.length ? "?" + params.join("&") : "");
}

function fetchTrips(origin, destination, maxFare) {
  const url = buildTripsUrl(origin, destination, maxFare);
  return fetch(url).then((res) =>
    res.json().then((data) => ({ ok: res.ok, status: res.status, data: data }))
  );
}

function loginUser(email, password) {
  return fetch(API_BASE + "/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email: email, password: password }),
  }).then((res) =>
    res.json().then((data) => ({ ok: res.ok, status: res.status, data: data }))
  );
}

function createBooking(tripId, seats, token) {
  return fetch(API_BASE + "/bookings", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + token,
    },
    body: JSON.stringify({ trip_id: tripId, seats: seats }),
  }).then((res) =>
    res.json().then((data) => ({ ok: res.ok, status: res.status, data: data }))
  );
}
