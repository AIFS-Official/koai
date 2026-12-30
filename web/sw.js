/* Ko〜AI service worker — empty-body push: we fetch the words ourselves, then knock. */
self.addEventListener("push", (e) => {
  e.waitUntil((async () => {
    let prof = "";
    const cs = await self.clients.matchAll({ type: "window" });
    for (const c of cs) {
      const m = (c.url || "").match(/profile=([\w-]+)/);
      if (m) { prof = m[1]; break; }
    }
    let j = {};
    try {
      j = await (await fetch("/push/latest" + (prof ? "?profile=" + prof : ""), { cache: "no-store" })).json();
    } catch (_) {}
    for (const c of cs) { try { c.postMessage({ koaiPush: j.text || "" }); } catch (_) {} }
    if (!j.text) return;
    await self.registration.showNotification(j.title || "Ko〜AI", {
      body: String(j.text).slice(0, 180),
      tag: "koai-" + (j.profile || prof || "now"),
      icon: "/icons/icon-192.png",
      data: { url: "/?profile=" + (j.profile || prof || "luna") }
    });
  })());
});

self.addEventListener("notificationclick", (e) => {
  e.notification.close();
  e.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((cs) => {
    for (const c of cs) if ("focus" in c) return c.focus();
    return self.clients.openWindow((e.notification.data && e.notification.data.url) || "/");
  }));
});
