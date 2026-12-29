/* The map of yards and the list beside it, moving together. Home page only.

   Point at the map and it leans in: a light follows you, crowded yards spread
   apart, and the nearest one rises off the land while its cars open in the
   list. Point at the list and the map leans in on that yard.

   The map is drawn from the same SVG the page shows without scripts, and
   yard-live.js supplies the springs and the sign. */
(function () {
  'use strict';
  var map = document.getElementById('yards-map'), list = document.querySelector('.yards-list'), picture = map.querySelector('img');
  if (!window.YWMove || !window.fetch) return;
  var Spring = window.YWMove.Spring, run = window.YWMove.run;
  var still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Where each yard sits on the 400 x 414 map.
  var PLACES = { 'boise': [127, 139], 'garden-city': [112, 132], 'nampa': [81.5, 150], 'caldwell': [66.8, 129.9], 'caldwell-2': [77, 119], 'twin-falls': [329.9, 312.5] };
  var WIDE = 400, TALL = 414;
  var FAR = 1300;     // how far off you're standing, in pixels. It sets the perspective.
  var TILT = 0.15;    // the most the land tips toward you, in radians
  var DEEP = 54;      // how thick the land is, in pixels
  var ROOM = 44;      // it leans in until yards are about this far apart, in pixels
  var REACH = 62;     // how close to a yard counts as pointing at it, on the map

  var yards = [], byKey = {}, current = null, shapes = null;
  var box = { w: 0, h: 0 }, unit = 1, ratio = 1, side = 0, foot = 0;
  var canvas = document.createElement('canvas'), pen = canvas.getContext('2d');

  // Everything about the land that moves.
  var power = new Spring(0, 0.55), zoom = new Spring(1, 0.62);
  var holdX = new Spring(200, 0.3), holdY = new Spring(207, 0.3);      // the spot it leans in on
  var lightX = new Spring(200, 0.42), lightY = new Spring(207, 0.42);
  var tipX = new Spring(0, 0.8), tipY = new Spring(0, 0.8);

  JSON.parse(document.getElementById('yards-data').textContent).forEach(function (yard) {
    var place = PLACES[yard.key], el = document.querySelector('[data-yard-key="' + yard.key + '"]');
    if (!el) return;
    yard = { key: yard.key, city: yard.city, count: yard.count, el: el, cars: el.querySelector('.yard-cars'), open: new Spring(el.open ? 1 : 0, 0.44) };
    if (place) { yard.x = place[0]; yard.y = place[1]; yard.size = new Spring(1, 0.36, 0.22); yard.lift = new Spring(0, 0.42, 0.28); }
    yards.push(yard);
    byKey[yard.key] = yard;
  });
  var pins = yards.filter(function (yard) { return yard.size; });
  // How far it is to each yard's closest neighbor.
  pins.forEach(function (pin) {
    pin.gap = Math.min.apply(null, pins.map(function (other) { return other === pin ? 999 : Math.hypot(pin.x - other.x, pin.y - other.y); }));
  });

  /* ---- Drawing ---- */
  function smooth(a, b, t) { t = Math.max(0, Math.min(1, (t - a) / (b - a))); return t * t * (3 - 2 * t); }

  // A spot on the land, z pixels above it, to where it shows on the screen.
  var turn = [1, 0, 1, 0];
  function at(x, y, z) {
    x = (holdX.x + (x - holdX.x) * zoom.x - WIDE / 2) * unit;
    y = (holdY.x + (y - holdY.x) * zoom.x - TALL / 2) * unit;
    var across = x * turn[0] + z * turn[1], deep = z * turn[0] - x * turn[1];
    var down = y * turn[2] - deep * turn[3], near = FAR / (FAR - y * turn[3] - deep * turn[2]);
    return [across * near + box.w / 2, down * near + box.h / 2];
  }
  function trace(shape) {
    pen.beginPath();
    shape.forEach(function (line) {
      for (var i = 0; i < line.length; i++) {
        var spot = at(line[i][0], line[i][1], 0);
        if (i) pen.lineTo(spot[0], spot[1]); else pen.moveTo(spot[0], spot[1]);
      }
    });
  }
  // The side of the land, from its edge down.
  function wall(line) {
    pen.beginPath();
    for (var i = 1; i < line.length; i++) {
      var a = at(line[i - 1][0], line[i - 1][1], 0), b = at(line[i][0], line[i][1], 0), c = at(line[i][0], line[i][1], -DEEP), d = at(line[i - 1][0], line[i - 1][1], -DEEP);
      pen.moveTo(a[0], a[1]); pen.lineTo(b[0], b[1]); pen.lineTo(c[0], c[1]); pen.lineTo(d[0], d[1]); pen.closePath();
    }
  }
  function light(color, stops) {
    var spot = at(lightX.x, lightY.x, 0), reach = Math.max(150, Math.min(280, box.w * 0.44)), fade = pen.createRadialGradient(spot[0], spot[1], 0, spot[0], spot[1], reach);
    stops.forEach(function (stop, i) { fade.addColorStop(i / (stops.length - 1), 'rgba(' + color + ',' + stop * Math.min(1, power.x) + ')'); });
    return fade;
  }

  function draw() {
    if (!shapes || !box.w) return;
    turn = [Math.cos(tipY.x), Math.sin(tipY.x), Math.cos(tipX.x), Math.sin(tipX.x)];
    var thin = unit * Math.sqrt(zoom.x), lit = power.x > 0.005;
    pen.setTransform(ratio, 0, 0, ratio, side * ratio, 0);
    pen.clearRect(-side, 0, box.w + side, box.h + foot);
    pen.lineJoin = pen.lineCap = 'round';

    if (tipX.x || tipY.x) {   // the side shows as it tips
      wall(shapes.edge);
      pen.fillStyle = '#25282A'; pen.fill();
      if (lit) { pen.fillStyle = light('255,236,226', [0.4, 0.14, 0]); pen.fill(); }
    }
    trace([shapes.edge]);
    pen.fillStyle = '#171817'; pen.fill();
    if (lit) {
      pen.globalCompositeOperation = 'source-atop';   // only where there's land
      var spot = at(lightX.x, lightY.x, 0);
      pen.fillStyle = light('255,234,224', [0.15, 0.09, 0.03, 0]);
      pen.beginPath(); pen.arc(spot[0], spot[1], 280, 0, 7); pen.fill();
      pen.globalCompositeOperation = 'source-over';
    }
    trace(shapes.counties);
    pen.lineWidth = 0.8 * thin; pen.strokeStyle = '#3A3E42'; pen.stroke();
    if (lit) { pen.strokeStyle = light('236,232,225', [0.6, 0.34, 0.1, 0]); pen.stroke(); }
    trace([shapes.edge]);
    pen.lineWidth = 1.6 * thin; pen.strokeStyle = '#8C8A85'; pen.stroke();
    if (lit) { pen.strokeStyle = light('255,244,230', [1, 0.6, 0.2, 0]); pen.stroke(); }

    pins.slice().sort(function (a, b) { return (a === current) - (b === current) || a.y - b.y; }).forEach(pin);
  }

  function pin(yard) {
    var size = (box.w < 480 ? 12 : 16) * yard.size.x, up = yard.lift.x, half = size / 2, cut = size * 0.42;
    var ground = at(yard.x, yard.y, 0), spot = at(yard.x, yard.y, 16 * up), x = spot[0], y = spot[1] - size * 0.62 * up;
    yard.top = [x, y - half, y + half];
    if (up > 0.01) {
      var shade = pen.createRadialGradient(0, 0, 0, 0, 0, size * 0.8);
      shade.addColorStop(0, 'rgba(0,0,0,' + 0.6 * Math.min(1, up) + ')'); shade.addColorStop(1, 'rgba(0,0,0,0)');
      pen.save(); pen.translate(ground[0], ground[1] + half * 0.5); pen.scale(1, 0.42); pen.fillStyle = shade;
      pen.beginPath(); pen.arc(0, 0, size * 0.8, 0, 7); pen.fill(); pen.restore();
    }
    pen.fillStyle = '#FF6B1A';
    pen.beginPath(); pen.moveTo(x - half, y - half); pen.lineTo(x + half - cut, y - half); pen.lineTo(x + half, y - half + cut); pen.lineTo(x + half, y + half); pen.lineTo(x - half, y + half); pen.closePath(); pen.fill();
    // Up close, a plate has a car on it.
    var car = window.YardCars && window.YardCars.crossover, show = smooth(20, 28, size);
    if (car && show) {
      pen.save(); pen.globalAlpha = show; pen.fillStyle = '#0D0E0E';
      pen.translate(x - size * 0.37, y + half - size * 0.51); pen.scale(size * 0.74 / 316.6, size * 0.74 / 316.6);
      pen.fill(car.body); pen.fill(car.tires); pen.fillStyle = '#FF6B1A'; pen.fill(car.panes); pen.restore();
    }
  }

  /* ---- Moving ---- */
  var sign = new window.YardSign(document.getElementById('map-sign'), { el: map, w: 0, still: still });

  var land = {
    step: function (dt) {
      var busy = false;
      function go(spring, close) { if (still) spring.jump(spring.goal); else if (spring.step(dt, close)) busy = true; }
      go(power, 0.004); go(zoom, 0.0006);
      go(holdX, 0.03); go(holdY, 0.03); go(lightX, 0.1); go(lightY, 0.1);
      go(tipX, 0.0002); go(tipY, 0.0002);
      pins.forEach(function (yard) { go(yard.size, 0.004); go(yard.lift, 0.004); });
      draw();
      if (current && current.top) sign.follow(current.top[0], current.top[1], current.top[2]);
      return busy;
    }
  };

  // Lean in on x, y (on the map), or on nothing.
  function lean(x, y) {
    var on = x !== undefined && !still;
    power.goal = on ? 1 : 0;
    if (on) {
      if (power.x < 0.03) { lightX.jump(x); lightY.jump(y); }
      if (zoom.x < 1.01) { holdX.jump(x); holdY.jump(y); }
      lightX.goal = holdX.goal = x; lightY.goal = holdY.goal = y;
    }
    tipX.goal = on ? (y / TALL - 0.5) * 2 * TILT : 0;
    tipY.goal = on ? (0.5 - x / WIDE) * 2 * TILT : 0;
    zoom.goal = on ? 1.1 : 1;
    pins.forEach(function (yard) {
      var close = on ? 1 - smooth(8, 95, Math.hypot(yard.x - x, yard.y - y)) : 0;
      zoom.goal = Math.max(zoom.goal, 1.1 + close * (Math.max(1.1, Math.min(2.1, ROOM / (yard.gap * unit))) - 1.1));
      yard.size.goal = (yard === current ? 1.75 : 1) + close * (yard === current ? 0.35 : 0.25);
      yard.lift.goal = on && yard === current ? 1 : 0;
    });
    run(land);
  }

  // Put the sign on a yard.
  function mark(yard) {
    if (!yard || !yard.size || yard === current) return;
    current = yard;
    sign.say({ title: yard.city, line: yard.count.toLocaleString('en-US') + ' vehicles' });
    sign.show();
  }

  /* ---- The list ---- */
  yards.forEach(function (yard) {
    yard.step = function (dt) {
      var busy = !still && yard.open.step(dt, 0.004), full = yard.cars.firstElementChild.offsetHeight;
      if (still) yard.open.jump(yard.open.goal);
      yard.cars.style.height = busy ? full * yard.open.x + 'px' : '';
      yard.el.style.setProperty('--open', yard.open.x);
      if (!busy && !yard.open.goal) { yard.el.open = false; yard.el.classList.remove('closing'); }
      if (band.row) band.move();
      return busy;
    };
    yard.el.removeAttribute('name');   // the browser would shut the last one with no motion
    yard.el.querySelector('summary').addEventListener('click', function (event) {
      event.preventDefault();
      open(yard.open.goal ? null : yard);
      if (band.row === yard.el) visit(yard); else { mark(yard); lean.apply(null, over || []); }
    });
    // Find in page opens them too.
    yard.el.addEventListener('toggle', function () { if (yard.el.open && !yard.open.goal) { yard.open.jump(1); open(yard); } });
  });
  // Opens one and shuts the rest, all at the same pace, so nothing below moves.
  function open(yard) {
    yards.forEach(function (one) {
      var goal = one === yard ? 1 : 0;
      if (one.open.goal === goal) return;
      one.open.goal = goal;
      one.el.classList.toggle('closing', !goal);
      if (goal) one.el.open = true;
      one.step(0);   // hold its height before anyone sees it
      run(one);
    });
  }

  // A soft band that slides down the list with the pointer.
  var band = {
    el: document.createElement('i'), y: new Spring(0, 0.3, 0.12), tall: new Spring(64, 0.3), on: new Spring(0, 0.24), row: null,
    show: function (row) {
      this.row = row;
      this.on.goal = row ? 1 : 0;
      if (row) this.move();
      run(this);
    },
    move: function () {
      this.y.goal = this.row.offsetTop; this.tall.goal = this.row.offsetHeight;
      if (still || this.on.x < 0.05) { this.y.jump(this.y.goal); this.tall.jump(this.tall.goal); }
      run(this);
    },
    step: function (dt) {
      var busy = false;
      if (still) this.on.jump(this.on.goal);
      [[this.y, 0.1], [this.tall, 0.1], [this.on, 0.004]].forEach(function (pair) { if (pair[0].step(dt, pair[1])) busy = true; });
      this.el.style.cssText = 'opacity:' + this.on.x + ';height:' + this.tall.x + 'px;transform:translateY(' + this.y.x + 'px)';
      return busy;
    }
  };
  band.el.className = 'yards-band';
  list.insertBefore(band.el, list.firstChild);

  /* ---- Pointing ---- */
  var over = null, waiting = null;   // over: where on the map we're leaning in
  function opened() { return yards.filter(function (yard) { return yard.open.goal; })[0]; }
  function rest() {
    clearTimeout(waiting);
    if (!over) return;
    over = null;
    map.classList.remove('on-yard');
    mark(opened());
    lean();
  }
  function visit(yard) {
    clearTimeout(waiting);
    if (!yard.size) return;
    over = [yard.x, yard.y];
    mark(yard);
    lean(yard.x, yard.y);
  }

  function point(event, now) {
    var edge = map.getBoundingClientRect(), x = (event.clientX - edge.left) / unit, y = (event.clientY - edge.top) / unit, best = null, near = REACH;
    // The nearest yard wins, and the one you're on holds a little tighter.
    pins.forEach(function (yard) {
      var gap = Math.hypot(yard.x - x, yard.y - y) * (over && yard === current ? 0.88 : 1);
      if (gap < near) { near = gap; best = yard; }
    });
    map.classList.toggle('on-yard', !!best);
    if (best && (best !== current || !best.open.goal)) {
      clearTimeout(waiting);
      mark(best);
      // Its cars open once you've settled on it, so passing by doesn't stir the list.
      waiting = setTimeout(function () { open(best); }, now ? 0 : 140);
    }
    over = [x, y];
    lean(x, y);
    return best;
  }

  window.YWMove.watch(map, function (event) { point(event); }, rest);
  map.addEventListener('click', function (event) {
    var yard = point(event, true);
    if (yard && !still) { yard.lift.v -= 7; yard.size.v += 5; run(land); }
  });

  list.addEventListener('pointerover', function (event) {
    if (event.pointerType !== 'mouse') return;
    var row = event.target.closest('.yard-row');
    if (row === band.row) return;
    band.show(row);
    if (row) visit(byKey[row.dataset.yardKey]); else rest();
  });
  list.addEventListener('pointerleave', function (event) { if (event.pointerType === 'mouse') { band.show(null); rest(); } });
  list.addEventListener('focusin', function (event) { if (event.target.matches('summary:focus-visible')) visit(byKey[event.target.parentNode.dataset.yardKey]); });
  list.addEventListener('focusout', function () { if (!band.row) rest(); });

  /* ---- Getting ready ---- */
  function fit() {
    if (!map.clientWidth || map.clientWidth === box.w) return;
    box = { w: map.clientWidth, h: map.clientHeight };
    unit = box.w / WIDE;
    ratio = Math.min(2, window.devicePixelRatio || 1);
    // Leaning in takes the land past its frame, so it has room to fade out there.
    side = Math.min(120, map.getBoundingClientRect().left);
    foot = window.innerWidth > 1000 ? 90 : 20;
    canvas.width = (box.w + side) * ratio; canvas.height = (box.h + foot) * ratio;
    canvas.style.cssText = 'left:' + -side + 'px;width:' + (box.w + side) + 'px;height:' + (box.h + foot) + 'px;--side:' + side + 'px;--foot:' + foot + 'px;--w:' + box.w + 'px;--h:' + box.h + 'px';
    sign.yard.w = box.w;
    sign.measure();
    lean.apply(null, over || []);
  }
  // The points of each line in a path. The far side of the state is never in
  // view, so those points can go.
  function lines(path) {
    return path.getAttribute('d').split('M').slice(1).map(function (part) {
      return part.match(/-?[\d.]+,-?[\d.]+/g).map(function (pair) { return pair.split(',').map(Number); })
        .filter(function (spot) { return spot[0] < 640 && spot[1] > -220; });
    }).filter(function (line) { return line.length > 1; });
  }
  function begin() {
    fetch(picture.src).then(function (response) { return response.text(); }).then(function (text) {
      var paths = new DOMParser().parseFromString(text, 'image/svg+xml').querySelectorAll('path');
      shapes = { counties: lines(paths[1]), edge: lines(paths[2])[0] };
      canvas.setAttribute('aria-hidden', 'true');
      map.appendChild(canvas);
      map.classList.add('live');
      fit();
      mark(opened() || pins[0]);
      lean();
      window.addEventListener('resize', fit);
    }).catch(function () { /* the plain map stays */ });
  }
  if (!('IntersectionObserver' in window)) begin();
  else new IntersectionObserver(function (entries, watcher) { if (entries[0].isIntersecting) { watcher.disconnect(); begin(); } }, { rootMargin: '800px' }).observe(map);
})();
