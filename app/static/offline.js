// Offline helpers, loaded on every page.
//  1. Registers the service worker (sw.js) and keeps the main pages saved for offline use.
//  2. Shows the "Offline, as of <time>" badge when a page or the map is a saved copy.
//  3. Saves crowd reports on the phone when there is no signal, and sends them later.
//  4. Wipes everything saved on this phone when the person signs out.
(function () {
  const QUEUE_KEY = "sat.queue";
  const PREWARM_KEY = "sat.prewarm";
  const MAX_QUEUED = 10; // a phone has no reason to save more than this
  const MAX_AGE_MS = 6 * 60 * 60 * 1000; // an outage report older than this is stale, so we drop it
  const PREWARM_EVERY_MS = 3 * 60 * 60 * 1000;
  const PREWARM_PAGES = ["/", "/lite", "/report", "/areas"];

  function when(iso) {
    return new Date(iso).toLocaleString("en-ZA", { dateStyle: "medium", timeStyle: "short" });
  }

  // ---- the badge -------------------------------------------------------------------------
  function showBadge(iso) {
    const place = () => {
      let badge = document.getElementById("offline-badge");
      if (!badge) {
        badge = document.createElement("div");
        badge.id = "offline-badge";
        badge.className = "offline-badge";
        badge.setAttribute("role", "status");
        const main = document.querySelector("main") || document.body;
        main.prepend(badge);
      }
      badge.textContent = `Offline, as of ${when(iso)}. This is the last copy saved on this phone, not live news.`;
    };
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", place);
    else place();
  }
  window.SAOffline = { showBadge };

  // ---- the queue -------------------------------------------------------------------------
  function readQueue() {
    try { return JSON.parse(localStorage.getItem(QUEUE_KEY)) || []; } catch (problem) { return []; }
  }
  function writeQueue(queue) {
    localStorage.setItem(QUEUE_KEY, JSON.stringify(queue));
    renderQueueStatus();
  }
  function newId() {
    if (crypto.randomUUID) return crypto.randomUUID();
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  }

  // Returns false when the queue is full.
  function enqueue(payload) {
    const queue = readQueue();
    if (queue.length >= MAX_QUEUED) return false;
    queue.push({ client_id: newId(), payload, queued_at: new Date().toISOString() });
    writeQueue(queue);
    return true;
  }

  let notice = ""; // the last thing that happened to the queue, in words
  let lastSent = null; // incident id of the last report that went through
  let flushing = false;
  let retryTimer = null;

  function renderQueueStatus() {
    const queue = readQueue();
    const box = document.getElementById("queue-status");
    if (!box) return;
    const lines = [];
    if (queue.length) lines.push(`${queue.length} saved report${queue.length === 1 ? "" : "s"} waiting to send.`);
    if (notice) lines.push(notice);
    box.hidden = lines.length === 0;
    box.textContent = lines.join(" ");
    const form = document.getElementById("report-result");
    if (form && lastSent) {
      form.replaceChildren("Report sent. ");
      const link = document.createElement("a");
      link.href = `/incidents/${lastSent}`;
      link.textContent = "See the incident";
      form.append(link, ".");
    }
  }

  async function flush() {
    if (flushing || !navigator.onLine) return;
    flushing = true;
    try {
      let queue = readQueue();
      const now = Date.now();
      const fresh = queue.filter((item) => now - Date.parse(item.queued_at) < MAX_AGE_MS);
      if (fresh.length !== queue.length) {
        notice = "A saved report was dropped because it was more than 6 hours old.";
        queue = fresh;
        writeQueue(queue);
      }
      while (queue.length) {
        const item = queue[0];
        let response;
        try {
          response = await fetch("/api/reports", {
            method: "POST",
            headers: { "content-type": "application/json" },
            body: JSON.stringify({ ...item.payload, client_id: item.client_id }),
          });
        } catch (problem) {
          return; // still no signal. Keep everything and try again later.
        }
        if (response.ok) {
          const body = await response.json();
          lastSent = body.incident_id;
          notice = "";
        } else if (response.status === 401) {
          notice = "Sign in to send your saved reports.";
          renderQueueStatus();
          return;
        } else if (response.status === 429) {
          const wait = Math.min(Number(response.headers.get("Retry-After")) || 3600, 3600);
          notice = "You are reporting too fast. Your saved reports will send later.";
          clearTimeout(retryTimer);
          retryTimer = setTimeout(flush, wait * 1000);
          renderQueueStatus();
          return;
        } else if (response.status >= 500) {
          return; // the server is struggling. Keep the report.
        } else {
          let reason = "The report was not accepted.";
          try { reason = (await response.json()).detail || reason; } catch (problem) { /* keep the default */ }
          notice = `A saved report was not accepted: ${typeof reason === "string" ? reason : "please check it and send it again."}`;
        }
        queue = readQueue().filter((other) => other.client_id !== item.client_id);
        writeQueue(queue);
      }
    } finally {
      flushing = false;
      renderQueueStatus();
    }
  }

  // ---- the report form -------------------------------------------------------------------
  function setUpReportForm() {
    const form = document.getElementById("report-form");
    if (!form) return;
    const result = document.getElementById("report-result");
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const data = new FormData(form);
      const saved = enqueue({
        service_id: Number(data.get("service_id")),
        description: String(data.get("description")).trim(),
        latitude: Number(data.get("latitude")),
        longitude: Number(data.get("longitude")),
      });
      if (!saved) {
        result.textContent = `You already have ${MAX_QUEUED} reports waiting. Please wait until they send.`;
        return;
      }
      form.reset();
      lastSent = null;
      notice = "";
      result.textContent = navigator.onLine
        ? "Sending..."
        : "No signal. Your report is saved on this phone and will send when you are back online.";
      await flush();
      if (!lastSent && readQueue().length && result.textContent === "Sending...") {
        result.textContent = "Your report is saved on this phone and will send when you are back online.";
      }
      renderQueueStatus();
    });
    const locate = document.getElementById("use-my-location");
    if (locate && navigator.geolocation) {
      locate.hidden = false;
      locate.addEventListener("click", () => {
        navigator.geolocation.getCurrentPosition(
          (position) => {
            form.elements.latitude.value = position.coords.latitude.toFixed(5);
            form.elements.longitude.value = position.coords.longitude.toFixed(5);
          },
          () => { result.textContent = "Could not read your location. Type it in instead."; }
        );
      });
    }
  }

  // ---- sign-out, service worker, start ---------------------------------------------------
  function wipeThisPhone() {
    localStorage.removeItem(QUEUE_KEY);
    localStorage.removeItem(PREWARM_KEY);
    if (window.caches) { caches.delete("sat-pages"); caches.delete("sat-api"); }
  }

  // The first time, the worker takes control of the page a moment after it starts. Saving the
  // pages before that would skip the worker, so we wait for it.
  function prewarmWhenControlled() {
    if (navigator.serviceWorker.controller) return prewarm();
    navigator.serviceWorker.addEventListener("controllerchange", prewarm, { once: true });
  }

  function prewarm() {
    const last = Number(localStorage.getItem(PREWARM_KEY)) || 0;
    const saveData = navigator.connection && navigator.connection.saveData;
    if (!navigator.onLine || saveData || Date.now() - last < PREWARM_EVERY_MS) return;
    localStorage.setItem(PREWARM_KEY, String(Date.now()));
    for (const path of PREWARM_PAGES) {
      fetch(path, { headers: { "x-sat-prewarm": "1" } }).catch(() => {});
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    renderQueueStatus();
    setUpReportForm();
    const signOut = document.querySelector('form[action="/auth/signout"]');
    if (signOut) signOut.addEventListener("submit", wipeThisPhone);
    flush();
  });
  window.addEventListener("online", flush);
  setInterval(() => { if (readQueue().length) flush(); }, 60 * 1000);

  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").then(() => navigator.serviceWorker.ready).then(prewarmWhenControlled).catch(() => {});
    });
  }
})();
