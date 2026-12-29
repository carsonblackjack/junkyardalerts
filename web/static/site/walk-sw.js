/* Opens the walk list when there's no signal. It only looks after /walk, and
   only keeps the lists this phone has opened. The end of walk.js starts it. */
var PATIENCE = 4000;   // how long to wait on a weak signal, in milliseconds

self.addEventListener('install', function () { self.skipWaiting(); });
self.addEventListener('activate', function (event) { event.waitUntil(self.clients.claim()); });

self.addEventListener('fetch', function (event) {
  var request = event.request, url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (request.mode === 'navigate') event.respondWith(page(request, url.pathname));
  // These have their version in the address, so the copy we kept is always right.
  else if (url.pathname.indexOf('/static/') === 0) event.respondWith(kept(request).then(function (copy) { return copy || fetch(request); }));
});

function kept(request) {
  return caches.open('walk').then(function (cache) { return cache.match(request); });
}

// The newest list if we can get it, or else the one we kept.
function page(request, path) {
  return new Promise(function (resolve, reject) {
    var copy = kept(path), timer = setTimeout(function () { copy.then(function (response) { if (response) resolve(response); }); }, PATIENCE);
    fetch(request).then(function (response) {
      clearTimeout(timer);
      if (response.ok) {
        var fresh = response.clone();
        copy.then(function () { return caches.open('walk'); }).then(function (cache) { return cache.put(path, fresh); });
      }
      resolve(response);
    }, function (problem) {
      clearTimeout(timer);
      copy.then(function (response) { if (response) resolve(response); else reject(problem); });
    });
  });
}
