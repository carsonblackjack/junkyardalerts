/* Home page: the yard picture answers the car picker, the map answers the
   list of yards. */
(function () {
  'use strict';
  var yards = JSON.parse(document.getElementById('yards-data').textContent);

  /* ---- Hero ---- */
  var hero = document.getElementById('hero-yard');
  var picture = hero.yard, sign = document.getElementById('sign'), pause = document.getElementById('hero-pause');
  var form = document.querySelector('.picker');
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // With no car picked, the sign visits real finds, one yard after another.
  var finds = [];
  for (var i = 0; i < 3; i++) {
    yards.forEach(function (yard) {
      if (yard.recent[i]) finds.push({ car: yard.recent[i], city: yard.city });
    });
  }
  var turn = 0, timer = null, paused = false, picked = false, onScreen = true;

  function showFind() {
    if (!picture || !finds.length || picked) return;
    var find = finds[turn % finds.length];
    var narrow = picture.w < 700;
    var at = picture.spot(turn, narrow ? [0.12, 0.6] : [0.5, 0.88]);
    if (!at) return;
    sign.hidden = true;
    sign.querySelector('.plate i').textContent = find.car.row;
    sign.querySelector('.sign-text b').textContent = find.car.name;
    sign.querySelector('.sign-text span').textContent = find.city + ', found ' + find.car.found.replace(/^[TY]/, function (letter) { return letter.toLowerCase(); });
    sign.hidden = false;
    // The sign slides over to stay on the page. Its pole stays on the car.
    var left = Math.max(12, Math.min(at.x - 34, picture.w - sign.offsetWidth - 12));
    sign.style.setProperty('--x', left + 'px');
    sign.style.setProperty('--y', at.y + 'px');
    sign.style.setProperty('--pole', at.x - left - 1 + 'px');
    turn++;
  }
  function run() {
    clearTimeout(timer);
    if (still || paused || picked || !onScreen || document.hidden) return;
    timer = setTimeout(function () { showFind(); run(); }, 4600);
  }

  if (picture) {
    showFind();
    run();
    if (!still && finds.length > 1) {
      pause.hidden = false;
      pause.addEventListener('click', function () {
        paused = !paused;
        pause.setAttribute('aria-label', paused ? 'Play the picture' : 'Pause the picture');
        pause.querySelector('use').setAttribute('href', paused ? '#i-play' : '#i-pause');
        if (!paused) showFind();
        run();
      });
    }
    document.addEventListener('visibilitychange', run);
    hero.addEventListener('yard:rebuilt', function () { if (!picked) { turn = Math.max(0, turn - 1); showFind(); } });
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) { onScreen = entries[0].isIntersecting; run(); }).observe(hero);
    }
  }

  // Once a car is picked, the picture shows every one of them instead.
  form.addEventListener('car:count', function (event) {
    var was = picked;
    picked = event.detail.total !== null;
    clearTimeout(timer);
    sign.hidden = picked;
    pause.hidden = picked || still;
    if (was && !picked) { showFind(); run(); }
  });

  // The wall of makes sets the picker.
  document.querySelectorAll('[data-pick-make]').forEach(function (button) {
    button.addEventListener('click', function () {
      form.elements.make.value = button.dataset.pickMake;
      form.elements.make.dispatchEvent(new Event('change', { bubbles: true }));
      window.scrollTo({ top: 0, behavior: still ? 'auto' : 'smooth' });
      form.elements.model.disabled = false;
      form.elements.model.focus({ preventScroll: true });
    });
  });

  /* ---- Map ---- */
  // Where each yard sits on the 400 x 414 map.
  var PINS = { 'boise': [127, 139], 'garden-city': [112, 132], 'nampa': [81.5, 150], 'caldwell': [66.8, 129.9], 'caldwell-2': [77, 119], 'twin-falls': [329.9, 312.5] };
  var map = document.getElementById('yards-map');
  var rows = {}, pins = {}, label = document.createElement('div');
  label.className = 'pin-label';
  label.setAttribute('aria-hidden', 'true');
  document.querySelectorAll('[data-yard-key]').forEach(function (row) {
    var key = row.dataset.yardKey, spot = PINS[key];
    rows[key] = row;
    if (!spot) return;
    var pin = document.createElement('span');
    pin.className = 'pin';
    pin.style.left = spot[0] / 4 + '%';
    pin.style.top = spot[1] / 4.14 + '%';
    map.appendChild(pin);
    pins[key] = pin;
    row.addEventListener('toggle', function () { if (row.open) mark(key); });
    row.querySelector('summary').addEventListener('mouseenter', function () { mark(key); });
  });
  map.appendChild(label);

  function mark(key) {
    if (!pins[key]) return;
    Object.keys(pins).forEach(function (other) { pins[other].classList.toggle('on', other === key); });
    var yard = yards.filter(function (item) { return item.key === key; })[0];
    label.textContent = yard.city + ', ' + yard.count.toLocaleString('en-US');
    label.style.left = pins[key].style.left;
    label.style.top = pins[key].style.top;
    label.classList.toggle('flip', PINS[key][0] > 200);
  }
  function open(key) {
    Object.keys(rows).forEach(function (other) { rows[other].open = other === key; });
    mark(key);
  }
  // The Treasure Valley pins sit close together, so the nearest one wins.
  function nearest(event) {
    var box = map.getBoundingClientRect(), best = null;
    var x = (event.clientX - box.left) / box.width * 400, y = (event.clientY - box.top) / box.height * 414;
    Object.keys(pins).forEach(function (key) {
      var gap = Math.hypot(PINS[key][0] - x, PINS[key][1] - y);
      if (!best || gap < best.gap) best = { key: key, gap: gap };
    });
    return best && best.gap < 60 ? best.key : null;
  }
  var last = null;
  map.addEventListener('mousemove', function (event) {
    var key = nearest(event);
    if (key && key !== last) { last = key; open(key); }
  });
  map.addEventListener('click', function (event) { var key = nearest(event); if (key) { last = key; open(key); } });
  Object.keys(rows).forEach(function (key) { if (rows[key].open) mark(key); });

  /* ---- Email ---- */
  // Hand the email to the sign-up page without putting it in the URL.
  document.getElementById('join').addEventListener('submit', function () {
    try { sessionStorage.setItem('yw-email', document.getElementById('join-email').value.trim()); } catch (error) { /* they can type it again */ }
  });
})();
