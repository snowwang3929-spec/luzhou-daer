// 每次发布新版本时递增 CACHE_VERSION，手机联网打开后会自动提示更新
const CACHE_VERSION = 'luzhou-daer-v1.1.0';

const CORE_ASSETS = [
  './',
  './index.html',
  './styles.css',
  './manifest.json',
  './icons/icon.svg',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './src/core/card.js',
  './src/core/rules.js',
  './src/core/hu_check.js',
  './src/core/player.js',
  './src/core/ai.js',
  './src/core/coach.js',
  './src/core/counter.js',
  './src/core/training.js',
  './src/core/game_core.js',
  './src/ui/sound.js',
  './src/ui/table_renderer.js',
  './src/ui/counter_panel.js',
  './src/ui/review_studio.js',
  './src/ui/training_studio.js',
  './src/ui/app.js',
  './sounds/baopai.wav',
  './sounds/chi.wav',
  './sounds/discard.wav',
  './sounds/draw.wav',
  './sounds/hu.wav',
  './sounds/long.wav',
  './sounds/pass.wav',
  './sounds/peng.wav',
  './sounds/select.wav',
  './sounds/zhao.wav',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_VERSION).then((cache) => cache.addAll(CORE_ASSETS))
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE_VERSION).map((k) => caches.delete(k)))
      )
      .then(() => self.clients.claim())
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'SKIP_WAITING') {
    self.skipWaiting();
  }
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const isStaticMedia = /\.(wav|mp3|png|svg|ico)$/i.test(url.pathname);

  if (isStaticMedia) {
    // 音效与图标体积稳定：优先读缓存，缺失再拉网络
    event.respondWith(
      caches.match(req).then((cached) => {
        if (cached) return cached;
        return fetch(req).then((resp) => {
          if (resp && resp.status === 200 && resp.type === 'basic') {
            const copy = resp.clone();
            caches.open(CACHE_VERSION).then((cache) => cache.put(req, copy));
          }
          return resp;
        });
      })
    );
    return;
  }

  // HTML / JS / CSS：联网优先（保证改完推送后打开即最新、避免新旧页面混用），断网秒切离线缓存
  event.respondWith(
    fetch(req)
      .then((resp) => {
        if (resp && resp.status === 200 && resp.type === 'basic') {
          const copy = resp.clone();
          caches.open(CACHE_VERSION).then((cache) => cache.put(req, copy));
        }
        return resp;
      })
      .catch(() => caches.match(req))
  );
});
