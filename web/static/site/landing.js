/* Home page: the yard pictures answer the pointer and the car picker. The map
   of yards is in yards-map.js. */
(function () {
  'use strict';
  var yards = JSON.parse(document.getElementById('yards-data').textContent);

  var form = document.querySelector('.picker'), still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var makes = {};
  [].forEach.call(form.elements.make.options, function (option) { makes[option.value] = option.text; });

  /* ---- What each car in the pictures is ----
     A thousand real cars from the yards, to name the ones you point at. Each
     name goes to a car of the right shape. Which yard and row it's in stays
     behind sign-up. */
  var piles = null, asked = null;   // {pickup: [[year, make, model, how many like it, shape], ...]}
  function learn() {
    if (!asked) asked = fetch('/api/cars').then(function (response) { return response.json(); }).then(function (cars) {
      piles = {};
      cars.forEach(function (car) { (piles[car[4]] = piles[car[4]] || []).push(car); });
    }).catch(function () { asked = null; });
    return asked;
  }
  // The car dealt to one in the picture. It keeps it from then on.
  function carAt(yard, index) {
    var shape = yard.cars[index].kind, car = yard.named[index], pile = piles && piles[shape] || [];
    if (car && car[4] === shape) return car;
    for (var i = 0; i < pile.length; i++) {
      car = pile.shift();
      pile.push(car);
      // Every car that fits what's picked is lit, so one that isn't can't be called that.
      if (yard !== picture || !wanted || !fits(car, wanted)) return (yard.named[index] = car);
    }
    return null;
  }
  function nameOf(year, make, model) { return year + ' ' + (makes[make] || make) + ' ' + window.YW.modelName(model); }

  /* ---- The two yards ---- */
  var hero = document.getElementById('hero-yard'), picture = hero.yard, pause = document.getElementById('hero-pause');
  var finds = [], turn = 0, timer = null, paused = false, picked = false, onScreen = true, pointing = false;
  var visited = {}, matches = {}, clicked = null;   // cars in the picture we've named: {title, line, row, make, model}
  var wanted = null;   // what's picked: [make, model, from, to]

  // With no car picked, the sign visits real finds, one yard after another.
  for (var i = 0; i < 3; i++) {
    yards.forEach(function (yard) {
      var car = yard.recent[i];
      if (car) finds.push({ row: car.row, title: car.name, make: car.make, model: car.model, shape: car.shape, line: yard.city + ', found ' + car.found.replace(/^[TY]/, function (letter) { return letter.toLowerCase(); }) });
    });
  }

  function sampled(yard, index, touch) {
    var car = carAt(yard, index), verb = touch ? 'Tap again' : 'Click';
    return car && {
      title: nameOf(car[0], car[1], car[2]), make: car[1], model: car[2],
      line: car[3] === 1 ? 'The only one. ' + verb + ' to watch for more.' : 'One of ' + car[3] + '. ' + verb + ' to see them all.'
    };
  }

  function about(yard, index, touch) { return matches[index] || toured(index) || sampled(yard, index, touch); }
  function toured(index) { var find = visited[index]; return find && find.shape === picture.cars[index].kind && find; }

  // Makes a yard answer the pointer. `go` is what clicking a car does.
  function liven(el, area, sign, know, go) {
    if (!el.yard || !window.YardLive) return null;
    var live = window.YardLive(el.yard, area, sign), leaving;
    el.yard.named = {};
    el.addEventListener('yard:rebuilt', function () { el.yard.named = {}; });
    function tell(event) {
      var words = event.detail.car >= 0 && know(el.yard, event.detail.car, event.detail.touch);
      clearTimeout(leaving);
      if (words) { sign.say(words); sign.show(); } else leaving = setTimeout(function () { sign.hide(); }, 120);
    }
    el.addEventListener('yard:point', function (event) {
      tell(event);
      if (event.detail.car >= 0 && !piles) learn().then(function () { if (live.at === event.detail.car) tell(event); });
    });
    el.addEventListener('yard:press', function (event) {
      var car = know(el.yard, event.detail.car, event.detail.touch);
      if (!car) return;
      live.press(event.detail.car);
      go(car, event.detail.car);
    });
    area.addEventListener('pointerenter', learn, { once: true });
    return live;
  }

  function showFind() {
    if (!finds.length || picked || pointing) return;
    var find = finds[turn % finds.length], at = picture.spot(turn, picture.w < 700 ? [0.12, 0.6] : [0.5, 0.88], find.shape);
    if (!at) return;
    visited[at.car] = find;
    sign.say(find);
    sign.put(at.x, at.y);
    turn++;
  }
  function run() {
    clearTimeout(timer);
    if (still || paused || picked || pointing || !onScreen || document.hidden) return;
    timer = setTimeout(function () { showFind(); run(); }, 4600);
  }

  if (picture) {
    var sign = new window.YardSign(document.getElementById('sign'), picture, [form, document.getElementById('tally')]);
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
    hero.addEventListener('yard:rebuilt', function () {
      visited = {}; matches = {};
      if (picked) nameMatches(); else { turn = Math.max(0, turn - 1); showFind(); }
    });
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries) { onScreen = entries[0].isIntersecting; run(); }).observe(hero);
    }

    liven(hero, document.querySelector('.hero'), sign, about, function (car, index) {
      if (matches[index]) { form.submit(); return; }
      var at = picture.cars[index];
      picture.from = { x: at.x, y: picture.rows[at.row].y, car: index };
      clicked = { car: index, title: car.title };
      form.pickCar(car);
    });
    // The tour waits while someone's pointing, and picks up once they've left.
    hero.addEventListener('yard:point', function (event) {
      var on = event.detail.car >= 0;
      if (on && !pointing && !picked) picture.show([]);
      pointing = on;
      clearTimeout(timer);
      if (!on && !picked) timer = setTimeout(function () { showFind(); run(); }, 1500);
    });

    // A car you've seen the name of has to light up if it fits what's picked.
    picture.known = function (key) {
      var want = key.split('|'), list = picture.from ? [picture.from.car] : [];
      if (want.length === 4) picture.cars.forEach(function (car, index) { if (seen(index, want)) list.push(index); });
      return list;
    };
  }
  // The name you've already seen on a car, if it's one of those picked.
  function seen(index, want) {
    var find = toured(index), car = find ? [find.title.slice(0, 4), find.make, find.model] : picture.named[index];
    return car && fits(car, want) ? nameOf(car[0], car[1], car[2]) : '';
  }
  function fits(car, want) { return car[1] === want[0] && (!want[1] || car[2] === want[1]) && car[0] >= want[2] && car[0] <= want[3]; }

  // Once a car is picked, the picture shows every one of them instead.
  form.addEventListener('car:count', function (event) {
    var was = picked, car = event.detail;
    picked = car.total !== null;
    wanted = car.total ? car.key.split('|') : null;
    clearTimeout(timer);
    pause.hidden = picked || still;
    matches = {};
    if (!picture) return;
    if (!pointing) sign.hide();
    if (was && !picked) { showFind(); run(); }
    nameMatches();
  });

  // Each car that's lit goes by the name of a real match.
  function nameMatches() {
    var want = wanted;
    if (want) window.YW.countsFor(want[0]).then(function (models) {
      if (want !== wanted) return;   // they've picked something else since
      var names = {};   // by shape
      Object.keys(models || {}).forEach(function (model) {
        var shape = models[model].shape, years = models[model].years, some = names[shape] = names[shape] || [];
        Object.keys(years).forEach(function (year) {
          if (fits([year, want[0], model], want)) for (var n = years[year]; n > 0; n--) some.push(nameOf(year, want[0], model));
        });
      });
      picture.cars.forEach(function (one, index) {
        if (!one.goal) return;
        var some = names[one.kind] || [], title = clicked && clicked.car === index ? clicked.title : seen(index, want) || some[index * 7919 % some.length];
        matches[index] = { title: title, line: 'Sign up free to see its row.' };
      });
      clicked = null;
      if (picture.live && picture.live.at >= 0) picture.live.tell('yard:point');
    });
  }

  // The orange yard at the bottom: a click up there takes you back to the top.
  var close = document.getElementById('close-yard');
  if (close.yard) {
    var closeSign = new window.YardSign(document.getElementById('close-sign'), close.yard, [document.getElementById('join'), document.querySelector('.close-alt a')]);
    liven(close, close.parentNode, closeSign, sampled, function (car) {
      setTimeout(function () {
        window.scrollTo({ top: 0, behavior: still ? 'auto' : 'smooth' });
        form.pickCar(car);
      }, still ? 0 : 450);
    });
  }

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

  /* ---- Email ---- */
  // Hand the email to the sign-up page without putting it in the URL.
  document.getElementById('join').addEventListener('submit', function () {
    try { sessionStorage.setItem('yw-email', document.getElementById('join-email').value.trim()); } catch (error) { /* they can type it again */ }
  });
})();
