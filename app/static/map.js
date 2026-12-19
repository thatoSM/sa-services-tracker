// Draws one circle per open incident on an OpenStreetMap map.
const COLOURS = {
  reported: "#b26a00",
  logged: "#8e24aa",
  fault_finding: "#b3261e",
  technicians_fixing: "#1a6fb3",
  restored: "#2e7d32",
};

const map = L.map("map").setView([-28.5, 24.7], 5); // centre of South Africa
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 18,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
}).addTo(map);

fetch("/api/incidents")
  .then((response) => {
    // The service worker adds this header when it hands back a saved copy (no signal).
    const asOf = response.headers.get("x-offline-as-of");
    if (asOf && window.SAOffline) window.SAOffline.showBadge(asOf);
    return response.json();
  })
  .then((incidents) => {
    const points = [];
    for (const incident of incidents) {
      if (incident.latitude === null || incident.longitude === null) continue; // no area yet
      const place = [incident.latitude, incident.longitude];
      points.push(place);
      const marker = L.circleMarker(place, {
        radius: 9,
        color: COLOURS[incident.stage],
        fillOpacity: 0.7,
      }).addTo(map);
      const link = document.createElement("a");
      link.href = `/incidents/${incident.id}`;
      link.textContent = incident.title; // textContent keeps odd characters from running as HTML
      const info = document.createElement("div");
      info.append(link, document.createElement("br"), `${incident.stage.replaceAll("_", " ")} - ${incident.confirmed_label}`);
      marker.bindPopup(info);
    }
    if (points.length) map.fitBounds(points, { padding: [30, 30], maxZoom: 12 });
  });
