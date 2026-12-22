const CACHE_NAME = 'on-go-ji-ju-cache-v64';
const ASSETS_TO_CACHE = [
  './',
  './manifest.json',
  './icon-192.png',
  './icon-512.png'
];

// 설치 단계: 경량 앱 셸만 즉시 프리캐싱하여 대기 시간 최소화
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      return cache.addAll(ASSETS_TO_CACHE).catch(() => {});
    }).then(() => self.skipWaiting())
  );
});

// 활성화 단계: 이전 캐시 청소
self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches.keys().then((keyList) => {
      return Promise.all(
        keyList.map((key) => {
          if (key !== CACHE_NAME) {
            return caches.delete(key);
          }
        })
      );
    }).then(() => self.clients.claim())
  );
});

// 네트워크 우선 (2.5초 타임아웃 시 캐시 즉시 반환) + OTA 쿼리(?t=)는 직접 통과
self.addEventListener('fetch', (event) => {
  if (event.request.method !== 'GET') return;
  if (!event.request.url.startsWith('http://') && !event.request.url.startsWith('https://')) return;
  if (event.request.url.includes('raw.githubusercontent.com') || event.request.url.includes('?t=')) return;

  event.respondWith(
    new Promise((resolve) => {
      let settled = false;
      const timer = setTimeout(() => {
        if (settled) return;
        caches.match(event.request).then((cached) => {
          if (cached && !settled) {
            settled = true;
            resolve(cached);
          }
        });
      }, 2500);

      fetch(event.request)
        .then((networkResponse) => {
          clearTimeout(timer);
          if (networkResponse && networkResponse.status === 200) {
            const responseToCache = networkResponse.clone();
            caches.open(CACHE_NAME).then((cache) => {
              cache.put(event.request, responseToCache).catch(() => {});
            });
          }
          if (!settled) {
            settled = true;
            resolve(networkResponse);
          }
        })
        .catch(() => {
          clearTimeout(timer);
          if (settled) return;
          caches.match(event.request).then((cachedResponse) => {
            if (cachedResponse) {
              settled = true;
              resolve(cachedResponse);
              return;
            }
            const accept = event.request.headers.get('accept') || '';
            if (accept.includes('text/html')) {
              caches.match('./index.html').then((fallback) => {
                if (!settled) {
                  settled = true;
                  resolve(fallback);
                }
              });
            }
          });
        });
    })
  );
});
