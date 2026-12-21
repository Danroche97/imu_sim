// Offline cache for the IMU Noise Lab. VERSION is stamped by tools/build_site.py from the content hash,
// so a new deploy replaces the old cache.
const VERSION = "361be7c4e637";
const CACHE = `imu-lab-${VERSION}`;
const CORE = [
  "./", "./index.html", "./app.css", "./app.js", "./manifest.webmanifest", "./data/index.json",
  "./data/noise_test_6h.json", "./data/noise_test_72h.json",
  "./vendor/uplot/uPlot.iife.min.js", "./vendor/uplot/uPlot.min.css", "./vendor/katex/katex.min.css",
  "./learn/noise_test_guide.html", "./learn/mems_gyro_primer.html",
  "./learn/figures/gyro_axes.png", "./learn/figures/sense_response.png", "./learn/figures/combs.png",
  "./icons/icon-192.png", "./icons/icon-512.png", "./icons/apple-touch-icon.png",
];

self.addEventListener("install", (e) => {
  e.waitUntil(caches.open(CACHE).then((c) => c.addAll(CORE)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (e) => {
  e.waitUntil(caches.keys().then((keys) => Promise.all(keys.filter((k) => k !== CACHE).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});

// Network first (so a new deploy shows up when online), cache as offline fallback.
self.addEventListener("fetch", (e) => {
  if (e.request.method !== "GET" || new URL(e.request.url).origin !== location.origin) return;
  e.respondWith(
    fetch(e.request).then((res) => {
      const copy = res.clone();
      caches.open(CACHE).then((c) => c.put(e.request, copy));
      return res;
    }).catch(() => caches.match(e.request, { ignoreSearch: true }))
  );
});
