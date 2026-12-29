/* The walk list: how far you are, which row is next, and a copy kept on the
   phone. Saving each check is app.js's job. */
(function () {
  'use strict';
  var list = document.getElementById('walk');
  if (!list) return;
  var boxes = [].slice.call(list.querySelectorAll('[data-spotted]')), stops = [].slice.call(list.querySelectorAll('.stop'));
  var go = document.getElementById('walk-go'), note = document.getElementById('walk-note'), more = document.getElementById('walk-more');
  var calm = matchMedia('(prefers-reduced-motion: reduce)').matches, next = null;
  function number(n) { return n.toLocaleString('en-US'); }

  /* ---- How far along you are, and where to go next ----
     Next is the first car left after the last one you checked off, so you can
     start from either end or skip a row. */
  var last = null, latest = Date.now() - 4 * 3600 * 1000;   // checks from another day don't count
  boxes.forEach(function (box) {
    var at = Date.parse(box.dataset.at);
    if (box.checked && at > latest) { latest = at; last = box; }
  });
  function update() {
    var shown = boxes.filter(function (box) { return !box.closest('.tick').hidden; });
    var left = shown.filter(function (box) { return !box.checked; }), seen = shown.length - left.length;
    document.getElementById('walk-seen').textContent = number(seen);
    document.getElementById('walk-total').textContent = number(shown.length);
    document.getElementById('walk-meter').style.setProperty('--share', seen / shown.length);
    stops.forEach(function (stop) { stop.hidden = !shown.some(function (box) { return stop.contains(box); }); });
    next = left.filter(function (box) { return last && last.compareDocumentPosition(box) & 4; })[0] || left[0] || null;
    var row = next && next.closest('.stop').querySelector('.plate').lastChild.textContent.trim();
    go.firstElementChild.textContent = !next ? (more ? 'Next yard' : 'That’s all of them') : row === '?' ? 'Next: no row listed' : 'Next: row ' + row;
    go.classList.toggle('main', !!next || !!more);
    go.disabled = !next && !more;
  }
  update();

  go.addEventListener('click', function () {
    var stop = next ? next.closest('.stop') : more;
    stop.scrollIntoView({ block: next ? 'center' : 'start', behavior: calm ? 'auto' : 'smooth' });
    if (!next) return;
    next.focus({ preventScroll: true });
    stop.classList.remove('here');
    void stop.offsetWidth;   // starts the flash over
    stop.classList.add('here');
  });

  // A car you've checked off folds down, so what's left moves up to you.
  document.addEventListener('yw:check', function (event) {
    var box = event.detail, stop = box.closest('.stop'), before = stop.offsetHeight;
    if (box.checked) {
      last = box;
      box.closest('.tick').querySelector('.tick-seen').textContent = 'Checked off today';
      if (navigator.vibrate) navigator.vibrate(12);
    } else if (last === box) last = null;
    update();
    var after = stop.offsetHeight;
    if (!calm && stop.animate && before !== after) {
      stop.animate([{ height: before + 'px' }, { height: after + 'px' }], { duration: 420, easing: 'cubic-bezier(.3, .9, .2, 1)' });
    }
  });

  /* ---- Only one of your watches ---- */
  var pick = document.getElementById('walk-pick'), place = 'yw-walk ' + location.pathname;
  function only(watch) {
    boxes.forEach(function (box) {
      var tick = box.closest('.tick');
      tick.hidden = !!watch && tick.dataset.watches.split(' ').indexOf(watch) < 0;
    });
    update();
  }
  if (pick) {
    var kept = null;
    try { kept = sessionStorage.getItem(place); } catch (error) { /* starts with all of them */ }
    var choice = kept && pick.querySelector('input[value="' + kept + '"]');
    if (choice) { choice.checked = true; only(kept); choice.parentNode.scrollIntoView({ block: 'nearest', inline: 'center' }); }
    pick.addEventListener('change', function (event) {
      try { sessionStorage.setItem(place, event.target.value); } catch (error) { /* lasts for this page */ }
      only(event.target.value);
    });
  }

  document.getElementById('walk-print').addEventListener('click', function () { window.print(); });

  /* ---- No signal ---- */
  var age = Date.now() / 1000 - list.dataset.made;
  function say(words) { note.textContent = words; note.hidden = !words; }
  var old = age > 1800 ? 'No signal, so this is the list from ' + new Date(list.dataset.made * 1000).toLocaleString('en-US', age > 64800 ? { month: 'short', day: 'numeric' } : { hour: 'numeric', minute: '2-digit' }) + '.' : '';
  say(old);
  document.addEventListener('yw:unsent', function (event) {
    say(event.detail === 'no signal' ? 'No signal. Your checks are safe on this phone.'
      : event.detail === 'logged out' ? 'You’re logged out. Log in and your checks will save.' : old);
  });

  // Keep this page and everything it needs on the phone, so it opens with no signal.
  if (navigator.serviceWorker && window.caches) {
    var ours = function (url) { return url.indexOf(location.origin + '/static/') === 0; };
    var parts = performance.getEntriesByType('resource').map(function (entry) { return entry.name; })
      .filter(function (url, i, all) { return ours(url) && all.indexOf(url) === i; });
    Promise.all([caches.open('walk'), navigator.serviceWorker.register('/walk/sw.js', { scope: '/walk' })]).then(function (ready) {
      var cache = ready[0];
      cache.keys().then(function (kept) {   // old versions of the same files
        kept.forEach(function (request) { if (ours(request.url) && parts.indexOf(request.url) < 0) cache.delete(request); });
      });
      // Pages the first time. After that, walk-sw.js keeps each one as it loads.
      var pages = ['/walk', location.pathname].map(function (path) {
        return cache.match(path).then(function (copy) {
          return copy || fetch(path).then(function (page) { if (page.ok && !page.redirected) return cache.put(path, page); });
        });
      });
      return Promise.all(pages.concat(cache.addAll(parts)));
    }).catch(function () { /* it still works with a signal */ });
  }
})();
