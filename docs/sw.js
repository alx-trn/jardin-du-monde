// Service worker du Jardin du monde : garde les fichiers pour le hors-ligne.
const CACHE = 'jardin-du-monde-3.0-1-4-907919';
const FICHIERS = ['./', 'index.html', 'manifest.webmanifest', 'icone-180.png', 'icone-512.png'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(FICHIERS)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys().then(k => Promise.all(k.filter(n => n !== CACHE).map(n => caches.delete(n))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  if (e.request.method !== 'GET') return;
  e.respondWith(caches.match(e.request, {ignoreSearch: true}).then(r => r || fetch(e.request).then(rep => {
    if (rep.ok && new URL(e.request.url).origin === location.origin) {
      const copie = rep.clone();
      caches.open(CACHE).then(c => c.put(e.request, copie));
    }
    return rep;
  }).catch(() => caches.match('index.html'))));
});
