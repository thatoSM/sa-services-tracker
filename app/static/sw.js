// Service worker: keeps the last good copy of the pages and the open-incident list, so the
// site still shows something when the phone has no signal. Everything it saves is shown with
// an "Offline, as of <time>" badge so nobody mistakes an old copy for live news.
//
// Change VERSION when this file or the saved shell files change. Old caches are deleted.
const VERSION = "v2";

// Web push alerts (push and notificationclick handlers) live in their own file.
importScripts("/static/push-sw.js");
const SHELL = `sat-shell-${VERSION}`;
const PAGES = "sat-pages"; // last good copy of each page (offline.js deletes it on sign-out)
const API = "sat-api"; // last good /api/incidents answer
const TILES = `sat-tiles-${VERSION}`; // map pictures the person has looked at
const MAX_TILES = 150;

const SHELL_FILES = [
  "/offline",
  "/static/style.css",
  "/static/offline.js",
  "/static/push.js",
  "/static/map.js",
  "/static/vendor/leaflet/leaflet.css",
  "/static/vendor/leaflet/leaflet.js",
  "/static/icons/icon-192.png",
  "/static/icons/icon-512.png",
];

// Pages worth keeping a copy of. /signin and /auth never are.
function pageIsKept(path) {
  return (
    ["/", "/lite", "/report", "/areas", "/municipalities"].includes(path) ||
    path.startsWith("/areas/") ||
    path.startsWith("/incidents/")
  );
}

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(SHELL).then((cache) => cache.addAll(SHELL_FILES)));
  self.skipWaiting();
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    (async () => {
      for (const name of await caches.keys()) {
        if ((name.startsWith("sat-shell-") || name.startsWith("sat-tiles-")) && !name.endsWith(VERSION)) {
          await caches.delete(name);
        }
      }
      await self.clients.claim();
    })()
  );
});

// Save a copy of a response with the time we saved it.
async function keep(cacheName, request, response) {
  const headers = new Headers(response.headers);
  headers.set("x-offline-as-of", new Date().toISOString());
  const copy = new Response(await response.clone().blob(), {
    status: response.status,
    statusText: response.statusText,
    headers,
  });
  const cache = await caches.open(cacheName);
  await cache.put(request, copy);
}

function asOfText(iso) {
  return new Date(iso).toLocaleString("en-ZA", { dateStyle: "medium", timeStyle: "short" });
}

// Hand back a saved page with the badge added at the top, so it works even on /lite,
// which has no scripts of its own.
async function savedPage(saved) {
  const asOf = saved.headers.get("x-offline-as-of");
  const html = await saved.text();
  const badge =
    '<div role="status" style="background:#fff3cd;border:1px solid #b26a00;padding:0.5rem;margin:0.5rem">' +
    `Offline, as of ${asOfText(asOf)}. This is the last copy saved on this phone, not live news.</div>`;
  const headers = new Headers({ "content-type": "text/html; charset=utf-8", "x-offline-as-of": asOf });
  return new Response(html.replace(/<body[^>]*>/i, (tag) => tag + badge), { headers });
}

async function pageRequest(request) {
  try {
    const response = await fetch(request);
    if (response.ok && !response.redirected) {
      const path = new URL(request.url).pathname;
      if (pageIsKept(path)) await keep(PAGES, new Request(request.url), response);
    }
    if (response.status < 500) return response;
  } catch (problem) {
    // No signal. Fall through to the saved copy.
  }
  const saved = await caches.match(new Request(request.url), { cacheName: PAGES });
  if (saved) return savedPage(saved);
  return (await caches.match("/offline", { cacheName: SHELL })) || Response.error();
}

async function apiRequest(request) {
  try {
    const response = await fetch(request);
    if (response.ok) await keep(API, new Request(request.url), response);
    return response;
  } catch (problem) {
    const saved = await caches.match(new Request(request.url), { cacheName: API });
    return saved || Response.error();
  }
}

async function tileRequest(request) {
  const cache = await caches.open(TILES);
  const saved = await cache.match(request.url);
  if (saved) return saved;
  try {
    // mode cors gives a real response we can measure. An opaque one costs several megabytes.
    const response = await fetch(request.url, { mode: "cors" });
    if (response.ok) {
      await cache.put(request.url, response.clone());
      const keys = await cache.keys();
      for (const old of keys.slice(0, Math.max(keys.length - MAX_TILES, 0))) await cache.delete(old);
    }
    return response;
  } catch (problem) {
    return Response.error();
  }
}

self.addEventListener("fetch", (event) => {
  const request = event.request;
  if (request.method !== "GET") return; // reports are queued by offline.js, never by us
  const url = new URL(request.url);

  if (url.hostname === "tile.openstreetmap.org") {
    event.respondWith(tileRequest(request));
  } else if (url.origin !== self.location.origin) {
    return;
  } else if (url.pathname === "/api/incidents") {
    event.respondWith(apiRequest(request));
  } else if (url.pathname.startsWith("/static/")) {
    event.respondWith(
      caches.match(request, { cacheName: SHELL }).then((saved) => saved || fetch(request))
    );
  } else if (request.mode === "navigate" || request.headers.get("x-sat-prewarm")) {
    event.respondWith(pageRequest(request));
  }
});
