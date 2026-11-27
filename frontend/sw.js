// Service Worker cho App Shell của Mầm Từ (Mục 6)
// Chỉ lưu bộ khung giao diện tĩnh; dữ liệu người học tách riêng trong IndexedDB theo tài khoản.

const CACHE_NAME = 'mam-tu-shell-v2';
const APP_SHELL = [
  '/',
  '/index.html',
  '/manifest.json',
  '/styles/mam-tu.css',
  '/js/app.js',
  '/js/api-client.js',
  '/js/idb-queue.js',
  '/js/shadowing-diff.js',
  '/icons/apple-touch-icon.png',
  '/icons/icon-192.png',
  '/icons/icon-512.png',
  '/icons/favicon.svg'
];

self.addEventListener('install', event => {
  event.waitUntil(
    caches.open(CACHE_NAME).then(cache => cache.addAll(APP_SHELL))
  );
  self.skipWaiting();
});

self.addEventListener('activate', event => {
  event.waitUntil(
    caches.keys().then(keys =>
      Promise.all(keys.filter(k => k !== CACHE_NAME).map(k => caches.delete(k)))
    )
  );
  self.clients.claim();
});

self.addEventListener('fetch', event => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Không bao giờ cache API của máy chủ trong Service Worker để tránh lộ dữ liệu giữa các phiên
  if (url.pathname.startsWith('/api/')) return;

  if (url.origin === self.location.origin) {
    event.respondWith(
      fetch(req)
        .then(res => {
          if (res && res.status === 200) {
            const copy = res.clone();
            caches.open(CACHE_NAME).then(c => c.put(req, copy));
          }
          return res;
        })
        .catch(() => caches.match(req).then(m => m || caches.match('/index.html')))
    );
  }
});

