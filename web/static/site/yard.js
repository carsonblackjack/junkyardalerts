/* The yard picture: a field of cars drawn from the YardWatch logo, one car
   for every vehicle in inventory. Cars light up to show a search, a watch,
   or a single find.

   <div class="yard" data-yard data-total="8418" data-lit="1" data-look="dusk"></div>

   data-total  how many cars to draw (one per vehicle in the yards)
   data-lit    how many to light up once it's drawn
   data-keep   "0 0.55" keeps the nearest lit cars in that part of the width,
               where a form or a card doesn't cover them
   data-look   dusk (default), orange, or paper

   Each element gets a `yard` object: light(count, seed), spot(index), and
   dress(look). It's decoration, so it stays hidden from screen readers; anything
   it shows is also written on the page. */
(function () {
  'use strict';

  var LOOKS = {
    dusk: {
      sky: ['rgba(13,14,14,0)', 'rgba(38,22,15,.75)', '#5C2C15'],
      ground: '#0B0C0C', far: '#6E3519', rim: '#A9643C', shadow: 'rgba(0,0,0,.45)',
      tones: ['#262A2D', '#2E3437', '#1F2325', '#383E42', '#444A4E', '#322725', '#242D36', '#3D2824', '#2B302B'],
      wheel: '#090A0A', lit: '#FF6B1A', litRim: '#FFB68A', litWheel: '#0D0E0E'
    },
    orange: {
      sky: ['rgba(255,107,26,0)', '#FF6B1A', '#FF6B1A'],
      ground: '#FF6B1A', far: '#DB540F', rim: null, shadow: 'rgba(120,40,0,.45)',
      tones: ['#16181A', '#1E2123', '#101112', '#272B2D', '#1A1614'],
      wheel: '#0B0C0C', lit: '#F6F2EA', litRim: '#FFFFFF', litWheel: '#0D0E0E'
    },
    paper: {
      sky: ['rgba(244,241,235,0)', 'rgba(244,241,235,0)', '#DDD6C9'],
      ground: '#E7E1D6', far: '#C9C1B3', rim: null, shadow: 'rgba(40,34,24,.22)',
      tones: ['#3A3F43', '#2B2F32', '#50565A', '#646A6E', '#473F3A'],
      wheel: '#191B1D', lit: '#FF6B1A', litRim: '#FF9A61', litWheel: '#0D0E0E'
    }
  };

  // The logo's car sits in a 316.6 x 158.5 box once its corner is moved to 0,0.
  var CAR_W = 316.6, CAR_H = 158.5;
  var GAP = 1.1;      // one car's slot, in car widths
  var STEP = 0.345;   // how far the next row back sits, in car widths
  var body, wheels;

  function carPaths() {
    if (body) return true;
    var source = document.querySelector('#yw-car path');
    if (!source) return false;
    // The logo is one path: the body with its two windows, then two wheels.
    var parts = source.getAttribute('d').split(/(?=M )/);
    var move = new DOMMatrix().translate(-99, -539);
    body = new Path2D(); wheels = new Path2D();
    body.addPath(new Path2D(parts.slice(0, 3).join(' ')), move);
    wheels.addPath(new Path2D(parts.slice(3).join(' ')), move);
    return true;
  }

  // Same picture every time for the same seed.
  function random(seed) {
    return function () {
      seed = seed + 0x6D2B79F5 | 0;
      var t = Math.imul(seed ^ seed >>> 15, 1 | seed);
      t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t;
      return ((t ^ t >>> 14) >>> 0) / 4294967296;
    };
  }
  function hash(text) {
    var h = 2166136261;
    for (var i = 0; i < text.length; i++) h = Math.imul(h ^ text.charCodeAt(i), 16777619);
    return h >>> 0;
  }
  function rgb(hex) { return [1, 3, 5].map(function (i) { return parseInt(hex.slice(i, i + 2), 16); }); }
  function mix(a, b, t) {
    var x = rgb(a), y = rgb(b);
    return 'rgb(' + x.map(function (v, i) { return Math.round(v + (y[i] - v) * t); }).join(',') + ')';
  }

  function Yard(el) {
    this.el = el;
    this.look = LOOKS[el.dataset.look] || LOOKS.dusk;
    this.total = Math.max(1, Math.min(+el.dataset.total || 8000, 40000));
    this.canvas = document.createElement('canvas');
    this.canvas.setAttribute('aria-hidden', 'true');
    el.appendChild(this.canvas);
    this.still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.lit = [];
    this.wanted = { count: +el.dataset.lit || 0, seed: el.dataset.seed || 'one' };
    this.build();
    this.light(this.wanted.count, this.wanted.seed);
    var self = this, width = this.w, timer;
    window.addEventListener('resize', function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        // Phones fire this when the address bar slides; only width matters.
        if (self.el.clientWidth === width) return;
        width = self.el.clientWidth;
        self.build();
        self.relight();
        self.el.dispatchEvent(new CustomEvent('yard:rebuilt'));
      }, 150);
    });
  }

  Yard.prototype.build = function () {
    var w = this.w = this.el.clientWidth, h = this.h = this.el.clientHeight;
    var ratio = this.ratio = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = Math.round(w * ratio);
    this.canvas.height = Math.round(h * ratio);
    this.ctx = this.canvas.getContext('2d');
    if (!w || !h) { this.rows = []; this.cars = []; return; }

    var front = Math.max(84, Math.min(178, w * 0.118));
    var horizon = this.horizon = h * (parseFloat(this.el.dataset.horizon) || 0.3);
    var base = h - front * 0.05;
    var ground = base - horizon - 2;
    var total = this.total;
    var perRow = w / (GAP * front);

    // Find how fast rows shrink so exactly `total` cars reach the horizon.
    var lo = 0.55, hi = 0.996, shrink = 0.85, i;
    var rowsFor = function (r) { return Math.log(1 + total * (1 / r - 1) / perRow) / Math.log(1 / r); };
    for (i = 0; i < 40; i++) {
      shrink = (lo + hi) / 2;
      if (front * STEP * (1 - Math.pow(shrink, rowsFor(shrink))) / (1 - shrink) < ground) lo = shrink; else hi = shrink;
    }

    // Park the cars, front row first, leaving a lane that runs to the horizon.
    var next = random(7), y = base, left = total, vanish = w * 0.5, laneFront = w * (w < 700 ? 0.8 : 0.7);
    this.rows = []; this.cars = [];
    for (i = 0; left > 0 && i < 400; i++) {
      var size = front * Math.pow(shrink, i), slot = size * GAP;
      var row = { y: y, w: size, from: this.cars.length };
      var lane = vanish + (laneFront - vanish) * (size / front), half = size * 0.36;
      var shift = next() * slot;
      for (var x = shift - slot * 1.4; x < w + slot * 0.2 && left > 0; x += slot) {
        var cx = x + (next() - 0.5) * size * 0.06;
        var tone = Math.floor(next() * 360);   // every look has 9, 5, or 5 tones
        if (cx + size > lane - half && cx < lane + half) { x = Math.max(x, lane + half - slot + next() * size * 0.05); continue; }
        this.cars.push({ row: i, x: cx, tone: tone, glow: 0, goal: 0, wait: 0 });
        left--;
      }
      row.to = this.cars.length;
      this.rows.push(row);
      y -= size * STEP;
    }
    this.sprites = {};
    this.draw();
  };

  // Each row's cars are drawn once at that row's size, then stamped.
  Yard.prototype.sprite = function (rowIndex, tone, lit) {
    if (!lit) tone %= this.look.tones.length;
    var key = rowIndex + (lit ? 'L' : '-' + tone);
    if (this.sprites[key]) return this.sprites[key];
    var look = this.look, row = this.rows[rowIndex], w = row.w, scale = w / CAR_W;
    var depth = Math.pow(Math.min(1, rowIndex / (this.rows.length * 0.55)), 1.25) * 0.94;
    var pad = Math.ceil(w * 0.1) + 2, ratio = this.ratio;
    var c = document.createElement('canvas');
    c.width = Math.ceil((w + pad * 2) * ratio);
    c.height = Math.ceil((CAR_H * scale + pad * 2) * ratio);
    var g = c.getContext('2d');
    g.scale(ratio, ratio);
    g.translate(pad, pad);
    g.scale(scale, scale);

    var paint = lit ? look.lit : mix(look.tones[tone], look.far, depth);
    if (w > 12) {
      g.fillStyle = lit && look.rim ? 'rgba(255,107,26,.32)' : look.shadow;
      g.beginPath(); g.ellipse(CAR_W / 2, CAR_H - 6, CAR_W * 0.53, 13, 0, 0, 7); g.fill();
    }
    var rim = lit ? look.litRim : (look.rim && w > 16 ? mix(look.rim, look.tones[tone], 0.35) : null);
    if (rim && w > 16) {
      g.save(); g.translate(0, -1.15 / scale); g.fillStyle = rim; g.fill(body, 'evenodd'); g.restore();
    }
    if (w > 12) {   // glass, seen through the window openings
      g.fillStyle = lit ? 'rgba(20,12,8,.82)' : mix(look.tones[tone], '#000000', 0.5);
      g.beginPath(); g.moveTo(30, 47); g.lineTo(62, 15); g.lineTo(186, 15); g.lineTo(215, 47); g.closePath(); g.fill();
    }
    g.fillStyle = paint; g.fill(body, 'evenodd');
    g.fillStyle = lit ? look.litWheel : mix(look.wheel, look.far, depth * 0.85); g.fill(wheels);
    return (this.sprites[key] = { image: c, pad: pad, w: w + pad * 2, h: CAR_H * scale + pad * 2, paint: paint });
  };

  Yard.prototype.draw = function () {
    var c = this.ctx, look = this.look, w = this.w, h = this.h, r, i;
    c.setTransform(this.ratio, 0, 0, this.ratio, 0, 0);
    c.clearRect(0, 0, w, h);
    var sky = c.createLinearGradient(0, 0, 0, this.horizon + 2);
    sky.addColorStop(0, look.sky[0]); sky.addColorStop(0.62, look.sky[1]); sky.addColorStop(1, look.sky[2]);
    c.fillStyle = sky; c.fillRect(0, 0, w, this.horizon + 2);
    var land = c.createLinearGradient(0, this.horizon, 0, this.horizon + (h - this.horizon) * 0.3);
    land.addColorStop(0, look.far); land.addColorStop(1, look.ground);
    c.fillStyle = land; c.fillRect(0, this.horizon + 1, w, h);

    for (r = this.rows.length - 1; r >= 0; r--) {
      var row = this.rows[r], size = row.w, small = size < 5;
      for (i = row.from; i < row.to; i++) {
        var car = this.cars[i];
        if (small) {
          c.fillStyle = car.glow > 0.5 ? look.lit : this.farPaint(r, car.tone);
          var s = car.glow > 0.5 ? Math.max(size, 2.2) : size;
          c.fillRect(car.x, row.y - s * 0.46, s * 0.94, Math.max(s * 0.3, 0.5));
          if (size > 2.4) c.fillRect(car.x + s * 0.14, row.y - s * 0.6, s * 0.5, s * 0.18);
          continue;
        }
        if (car.glow < 1) this.stamp(this.sprite(r, car.tone, false), car, row, 1);
        if (car.glow > 0) this.stamp(this.sprite(r, 0, true), car, row, car.glow);
      }
    }
    c.globalAlpha = 1;
  };

  Yard.prototype.farPaint = function (r, tone) {
    tone %= this.look.tones.length;
    var key = 'f' + r + '-' + tone;
    if (!this.sprites[key]) {
      var depth = Math.pow(Math.min(1, r / (this.rows.length * 0.55)), 1.25) * 0.94;
      this.sprites[key] = mix(this.look.tones[tone], this.look.far, depth);
    }
    return this.sprites[key];
  };

  Yard.prototype.stamp = function (sprite, car, row, alpha) {
    this.ctx.globalAlpha = alpha;
    this.ctx.drawImage(sprite.image, car.x - sprite.pad, row.y - sprite.h + sprite.pad, sprite.w, sprite.h);
  };

  /* Light up `count` cars. The same seed always picks the same cars. A few
     are always near the front, so a small count still shows. */
  Yard.prototype.light = function (count, seed) {
    this.wanted = { count: count, seed: seed || 'one' };
    var next = random(hash(String(this.wanted.seed))), cars = this.cars, picked = {}, list = [], self = this;
    count = Math.min(count, cars.length);
    var add = function (index) { if (!picked[index]) { picked[index] = 1; list.push(index); return true; } };
    var near = this.rows.filter(function (row, i) { return i > 0 && row.w > 34; });
    var close = Math.min(count, Math.max(1, Math.round(count * 0.04) + 2));
    var keep = (this.w > 900 && this.el.dataset.keep || '0 1').split(' ');
    var tries = 0;
    while (near.length && list.length < close && tries++ < 400) {
      var row = near[Math.floor(next() * near.length)];
      var index = row.from + Math.floor(next() * (row.to - row.from));
      var car = cars[index];
      if (car && car.x > self.w * keep[0] + row.w * 0.2 && car.x + row.w < self.w * keep[1] - row.w * 0.2) add(index);
    }
    while (list.length < count) add(Math.floor(next() * cars.length));
    this.show(list);
  };

  /* Light up one car, somewhere in the middle of the picture, and say where
     it is: {x, y} is the top of its roof. */
  Yard.prototype.spot = function (turn, range) {
    range = range || [0.55, 0.9];
    var rows = [2, 3, 4, 3, 2, 4], r = Math.min(rows[turn % rows.length], this.rows.length - 1);
    var row = this.rows[r];
    if (!row) return null;
    var goal = this.w * (range[0] + (range[1] - range[0]) * ((turn * 0.618) % 1)), best = null;
    for (var i = row.from; i < row.to; i++) {
      var car = this.cars[i], gap = Math.abs(car.x + row.w / 2 - goal);
      if (car.x > 8 && car.x + row.w < this.w - 8 && (!best || gap < best.gap)) best = { i: i, gap: gap };
    }
    if (!best) return null;
    this.wanted = null;
    this.show([best.i]);
    var found = this.cars[best.i];
    return { x: found.x + row.w * 0.38, y: row.y - CAR_H * row.w / CAR_W, w: row.w };
  };

  Yard.prototype.dress = function (look) {
    if (this.look === LOOKS[look]) return;
    this.look = LOOKS[look];
    this.sprites = {};
    this.draw();
  };
  Yard.prototype.relight = function () { if (this.wanted) this.light(this.wanted.count, this.wanted.seed); };

  Yard.prototype.show = function (list) {
    var goals = {}, self = this, start = null;
    list.forEach(function (i) { goals[i] = 1; });
    this.lit = list;
    this.cars.forEach(function (car, i) {
      car.goal = goals[i] ? 1 : 0;
      car.start = car.glow;
      car.wait = car.goal ? (car.x / self.w) * 420 : 0;   // sweeps left to right
    });
    cancelAnimationFrame(this.frame);
    if (this.still || document.hidden) {
      this.cars.forEach(function (car) { car.glow = car.goal; });
      this.draw();
      return;
    }
    var tick = function (now) {
      if (start === null) start = now;
      var busy = false, t = now - start;
      self.cars.forEach(function (car) {
        if (car.glow === car.goal) return;
        var p = Math.max(0, Math.min(1, (t - car.wait) / (car.goal ? 260 : 200)));
        car.glow = p >= 1 ? car.goal : car.start + (car.goal - car.start) * p;
        if (p < 1) busy = true;
      });
      self.draw();
      if (busy) self.frame = requestAnimationFrame(tick);
    };
    this.frame = requestAnimationFrame(tick);
  };

  window.YardPicture = function (el) {
    if (el.yard) return el.yard;
    if (!window.Path2D || !window.DOMMatrix || !carPaths()) return null;
    return (el.yard = new Yard(el));
  };
  document.querySelectorAll('[data-yard]').forEach(window.YardPicture);
})();
