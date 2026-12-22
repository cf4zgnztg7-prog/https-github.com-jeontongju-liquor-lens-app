const CACHE_NAME = 'on-go-ji-ju-cache-v61';
const ASSETS_TO_CACHE = [
  './',
  './index.html',
  './globalLiquorDatabase.js',
  './globalLiquorDatabase.json',
  './manifest.json',
  './apple-touch-icon.png',
  './icon-192.png',
  './icon-512.png',
  './favicon.ico'
];

// 설치 단계: 핵심 리소스 사전 캐싱
self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) => {
      console.log('[ServiceWorker] Pre-caching offline pages');
      return cache.addAll(ASSETS_TO_CACHE).catch((err) => {
        console.warn('[ServiceWorker] Some assets could not be cached on install:', err);
      });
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
            console.log('[ServiceWorker] Removing old cache', key);
            return caches.delete(key);
          }
        })
      );
    }).then(() => self.clients.claim())
  );
});

// 네트워크 우선 후 캐시 폴백 (오프라인 지원)
self.addEventListener('fetch', (event) => {
  // GET + http(s) 요청만 캐싱 처리
  if (event.request.method !== 'GET') return;
  if (!event.request.url.startsWith('http://') && !event.request.url.startsWith('https://')) return;

  event.respondWith(
    fetch(event.request)
      .then((networkResponse) => {
        // 성공적인 응답이면 캐시에 사본 저장 (오프라인에서도 동작하도록)
        if (networkResponse && networkResponse.status === 200) {
          const responseToCache = networkResponse.clone();
          caches.open(CACHE_NAME).then((cache) => {
            cache.put(event.request, responseToCache).catch(() => {});
          });
        }
        return networkResponse;
      })
      .catch(() => {
        // 네트워크 연결 실패(오프라인) 시 로컬 캐시에서 즉시 제공
        return caches.match(event.request).then((cachedResponse) => {
          if (cachedResponse) {
            return cachedResponse;
          }
          // 기본 fallback으로 상대경로 ./index.html 반환 (서브경로 배포 호환)
          const accept = event.request.headers.get('accept') || '';
          if (accept.includes('text/html')) {
            return caches.match('./index.html');
          }
        });
      })
  );
});
