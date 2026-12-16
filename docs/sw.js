// Service worker du Jardin du monde : garde les fichiers pour le hors-ligne.
const CACHE = 'jardin-du-monde-10.0-1-4-2f15e8';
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
  const url = new URL(e.request.url);
  if (url.origin !== location.origin) return;
  // Réseau d'abord : on a toujours la dernière version quand on est en ligne,
  // et la copie gardée en mémoire quand on est hors ligne.
  e.respondWith(fetch(e.request, {cache: 'no-cache'}).then(rep => {
    if (rep.ok) { const copie = rep.clone(); caches.open(CACHE).then(c => c.put(e.request, copie)); }
    return rep;
  }).catch(() => caches.match(e.request, {ignoreSearch: true})
    .then(r => r || (e.request.mode === 'navigate' ? caches.match('index.html') : undefined))));
});
