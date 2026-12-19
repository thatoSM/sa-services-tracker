// The "Alert me" button on a suburb page. Alerts are opt-in: nothing happens until you press it.
(function () {
  const box = document.getElementById("push-box");
  if (!box) return;
  const areaId = Number(box.dataset.areaId);
  const button = box.querySelector("button");
  const message = box.querySelector(".push-message");

  function say(text) { message.textContent = text; }

  function toBytes(base64) {
    const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
    return Uint8Array.from(atob(padded), (c) => c.charCodeAt(0));
  }

  function toBase64Url(buffer) {
    const text = btoa(String.fromCharCode(...new Uint8Array(buffer)));
    return text.replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }

  async function post(path, body) {
    return fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  }

  async function getRegistration() {
    // The offline worker (sw.js) imports the alert handler. Registering it again is harmless, and
    // it means alerts work even if this script runs before offline.js has registered it.
    return (await navigator.serviceWorker.getRegistration()) || navigator.serviceWorker.register("/sw.js");
  }

  async function setState(following) {
    button.dataset.following = following ? "yes" : "no";
    button.textContent = following ? "Stop alerts for this suburb" : "Alert me about this suburb";
  }

  async function start() {
    if (!("serviceWorker" in navigator && "PushManager" in window && "Notification" in window)) {
      say("This browser cannot receive push alerts.");
      return;
    }
    const keyResponse = await fetch("/api/push/public-key");
    if (!keyResponse.ok) {
      say("Alerts are not switched on for this site yet.");
      return;
    }
    const { public_key: publicKey } = await keyResponse.json();
    const registration = await getRegistration();
    const existing = await registration.pushManager.getSubscription();
    let following = false;
    if (existing) {
      const answer = await post("/api/push/status", { endpoint: existing.endpoint, area_id: areaId });
      following = answer.ok && (await answer.json()).subscribed;
    }
    setState(following);
    button.hidden = false;

    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const ready = await navigator.serviceWorker.ready;
        let subscription = await ready.pushManager.getSubscription();
        if (button.dataset.following === "yes") {
          const answer = await post("/api/push/unsubscribe", { endpoint: subscription.endpoint, area_id: areaId });
          const { still_following: left } = await answer.json();
          if (left === 0) await subscription.unsubscribe();
          setState(false);
          say("Alerts for this suburb are off.");
          return;
        }
        if ((await Notification.requestPermission()) !== "granted") {
          say("Alerts are blocked. Allow notifications for this site in your browser settings, then try again.");
          return;
        }
        subscription = subscription || (await ready.pushManager.subscribe({
          userVisibleOnly: true,
          applicationServerKey: toBytes(publicKey),
        }));
        const answer = await post("/api/push/subscribe", {
          endpoint: subscription.endpoint,
          keys: { p256dh: toBase64Url(subscription.getKey("p256dh")), auth: toBase64Url(subscription.getKey("auth")) },
          area_id: areaId,
        });
        if (!answer.ok) {
          say((await answer.json()).detail || "Could not turn alerts on.");
          return;
        }
        setState(true);
        say("Alerts are on. You will get one when an incident here changes stage.");
      } catch (error) {
        say("Something went wrong turning alerts on or off.");
      } finally {
        button.disabled = false;
      }
    });
  }

  start().catch(() => say("Alerts are not available right now."));
})();
