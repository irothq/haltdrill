// SPDX-License-Identifier: Apache-2.0
// Service Worker: hält nur die Hülle der App (HTML, Skript, Stil, Symbole) für den Start ohne
// Netz. Die API wird nie zwischengespeichert: ein Zustand oder Knopfdruck aus dem Cache wäre
// gefährlich falsch.
"use strict";
const NAME = "haltdrill-huelle-1";
const HUELLE = ["/", "/app.js", "/app.css", "/manifest.webmanifest", "/icon.svg", "/icon-180.png"];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(NAME).then((c) => c.addAll(HUELLE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(
    caches.keys()
      .then((namen) => Promise.all(namen.filter((n) => n !== NAME).map((n) => caches.delete(n))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== "GET" || url.origin !== self.location.origin
      || url.pathname.startsWith("/api/")) {
    return; // Netz, ohne Zwischenspeicher
  }
  e.respondWith(
    fetch(e.request)
      .then((antwort) => {
        if (antwort.ok) {
          const kopie = antwort.clone();
          caches.open(NAME).then((c) => c.put(e.request, kopie));
        }
        return antwort;
      })
      .catch(() => caches.match(e.request))
  );
});
