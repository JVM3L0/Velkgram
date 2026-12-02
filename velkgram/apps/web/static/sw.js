// Service worker for Web Push: shows each alert and opens the app when it is tapped.
"use strict";

const FALLBACK_URL = "/alerts";
const ICON = "/static/apple-touch-icon.png";

// Only a path on this site is trusted; anything else goes to the alert list.
function safeUrl(value) {
  if (typeof value !== "string" || !value.startsWith("/")) return FALLBACK_URL;
  if (value.startsWith("//") || value.includes("\\")) return FALLBACK_URL;
  if (/[\u0000-\u001f\u007f]/.test(value)) return FALLBACK_URL;
  return value;
}

self.addEventListener("push", (event) => {
  // Browsers require a visible notification for every push, so a bad payload still shows one.
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch (_err) {
    data = {};
  }
  if (data === null || typeof data !== "object") data = {};
  const title = typeof data.title === "string" && data.title ? data.title : "Velkgram";
  const body = typeof data.body === "string" ? data.body : "";
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      icon: ICON,
      data: { url: safeUrl(data.url) },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = safeUrl(event.notification.data && event.notification.data.url);
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      for (const client of windows) {
        if ("focus" in client) {
          return client
            .focus()
            .then((focused) => (focused && "navigate" in focused ? focused.navigate(url) : undefined));
        }
      }
      return self.clients.openWindow(url);
    }),
  );
});
