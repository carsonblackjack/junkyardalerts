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
   dress(look). It fires "yard:rebuilt" when it's first drawn and again when
   its width changes. It's decoration, so it stays hidden from screen readers;
   anything it shows is also written on the page. On the home page,
   yard-live.js makes it answer the pointer. */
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
  var SMALL = 5;      // cars narrower than this are specks
  var LIT = 9;        // a sheet's last cell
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
    window.YardPicture.car = { body: body, wheels: wheels };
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
    this.rows = []; this.cars = []; this.active = [];
    this.wanted = { count: +el.dataset.lit || 0, seed: el.dataset.seed || 'one' };
    var self = this, width, timer;
    function begin() {
      width = self.el.clientWidth;
      self.build();
      self.draw();
      self.relight();
      self.canvas.classList.add('drawn');
      self.el.dispatchEvent(new CustomEvent('yard:rebuilt'));
    }
    // The words on the page go first. The picture is drawn right after them.
    requestAnimationFrame(function () { setTimeout(begin, 0); });
    window.addEventListener('resize', function () {
      clearTimeout(timer);
      // Phones fire this when the address bar slides; only width matters.
      timer = setTimeout(function () { if (width !== undefined && self.el.clientWidth !== width) begin(); }, 150);
    });
  }

  Yard.prototype.build = function () {
    var w = this.w = this.el.clientWidth, h = this.h = this.el.clientHeight;
    var ratio = this.ratio = Math.min(2, window.devicePixelRatio || 1);
    this.canvas.width = Math.round(w * ratio);
    this.canvas.height = Math.round(h * ratio);
    this.ctx = this.canvas.getContext('2d');
    this.rows = []; this.cars = []; this.active = [];
    if (!w || !h) return;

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
    for (i = 0; left > 0 && i < 400; i++) {
      var size = front * Math.pow(shrink, i), slot = size * GAP;
      var row = { y: y, w: size, from: this.cars.length, small: size < SMALL };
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
    this.paint();
  };

  // How far a row's color has faded toward the horizon.
  Yard.prototype.depth = function (rowIndex) {
    return Math.pow(Math.min(1, rowIndex / (this.rows.length * 0.55)), 1.25) * 0.94;
  };

  /* What never changes between frames, drawn once: the sky, the ground, and
     the cars at the back that are too small to have a shape. */
  Yard.prototype.paint = function () {
    if (!this.rows.length) return;
    var look = this.look, w = this.w, h = this.h, tones = look.tones.length, self = this, sheet;
    // Nearer cars are stamped from sheets, and rows of about the same size share one.
    this.rows.forEach(function (row, i) {
      if (!sheet || row.w > 40 || sheet.w / row.w > 1.16) sheet = { w: row.w, depth: self.depth(i) };
      row.sheet = sheet;
    });
    var back = this.back = document.createElement('canvas');
    back.width = this.canvas.width; back.height = this.canvas.height;
    var c = back.getContext('2d');
    c.scale(this.ratio, this.ratio);
    var sky = c.createLinearGradient(0, 0, 0, this.horizon + 2);
    sky.addColorStop(0, look.sky[0]); sky.addColorStop(0.62, look.sky[1]); sky.addColorStop(1, look.sky[2]);
    c.fillStyle = sky; c.fillRect(0, 0, w, this.horizon + 2);
    var land = c.createLinearGradient(0, this.horizon, 0, this.horizon + (h - this.horizon) * 0.3);
    land.addColorStop(0, look.far); land.addColorStop(1, look.ground);
    c.fillStyle = land; c.fillRect(0, this.horizon + 1, w, h);

    for (var r = this.rows.length - 1; r >= 0 && this.rows[r].small; r--) {
      var row = this.rows[r], depth = this.depth(r), groups = [];
      for (var i = row.from; i < row.to; i++) {
        var tone = this.cars[i].tone % tones;
        this.speck(groups[tone] || (groups[tone] = new Path2D()), this.cars[i].x, row.y, row.w);
      }
      groups.forEach(function (group, tone) { c.fillStyle = mix(look.tones[tone], look.far, depth); c.fill(group); });
    }
  };

  // A car at the back: a sliver for the body, and another for the roof.
  Yard.prototype.speck = function (path, x, y, size) {
    path.rect(x, y - size * 0.46, size * 0.94, Math.max(size * 0.3, 0.5));
    if (size > 2.4) path.rect(x + size * 0.14, y - size * 0.6, size * 0.5, size * 0.18);
  };

  // A sheet has a cell for each tone and one lit, filled in as they're needed.
  Yard.prototype.openSheet = function (sheet) {
    var scale = sheet.scale = sheet.w / CAR_W, pad = sheet.pad = Math.ceil(sheet.w * 0.1) + 2;
    sheet.cw = Math.ceil((sheet.w + pad * 2) * this.ratio);
    sheet.ch = Math.ceil((CAR_H * scale + pad * 2) * this.ratio);
    sheet.canvas = document.createElement('canvas');
    sheet.canvas.width = sheet.cw * 5; sheet.canvas.height = sheet.ch * 2;
    sheet.pen = sheet.canvas.getContext('2d');
    sheet.done = {};
  };

  Yard.prototype.fillCell = function (sheet, cell) {
    var look = this.look, g = sheet.pen, w = sheet.w, lit = cell === LIT, tone = look.tones[cell], ratio = this.ratio;
    g.setTransform(ratio * sheet.scale, 0, 0, ratio * sheet.scale, (cell % 5) * sheet.cw + sheet.pad * ratio, Math.floor(cell / 5) * sheet.ch + sheet.pad * ratio);
    if (w > 12) {
      g.fillStyle = lit && look.rim ? 'rgba(255,107,26,.32)' : look.shadow;
      g.beginPath(); g.ellipse(CAR_W / 2, CAR_H - 6, CAR_W * 0.53, 13, 0, 0, 7); g.fill();
    }
    var rim = lit ? look.litRim : (look.rim ? mix(look.rim, tone, 0.35) : null);
    if (rim && w > 16) {
      g.save(); g.translate(0, -1.15 / sheet.scale); g.fillStyle = rim; g.fill(body, 'evenodd'); g.restore();
    }
    if (w > 12) {   // glass, seen through the window openings
      g.fillStyle = lit ? 'rgba(20,12,8,.82)' : mix(tone, '#000000', 0.5);
      g.beginPath(); g.moveTo(30, 47); g.lineTo(62, 15); g.lineTo(186, 15); g.lineTo(215, 47); g.closePath(); g.fill();
    }
    g.fillStyle = lit ? look.lit : mix(tone, look.far, sheet.depth); g.fill(body, 'evenodd');
    g.fillStyle = lit ? look.litWheel : mix(look.wheel, look.far, sheet.depth * 0.85); g.fill(wheels);
    sheet.done[cell] = true;
  };

  Yard.prototype.stamp = function (cell, car, row, alpha) {
    var sheet = row.sheet, grow = row.w / sheet.w;
    if (!sheet.canvas) this.openSheet(sheet);
    if (!sheet.done[cell]) this.fillCell(sheet, cell);
    this.ctx.globalAlpha = alpha;
    this.ctx.drawImage(sheet.canvas, (cell % 5) * sheet.cw, Math.floor(cell / 5) * sheet.ch, sheet.cw, sheet.ch,
      car.x - sheet.pad * grow, row.y - (sheet.pad + CAR_H * sheet.scale) * grow, sheet.cw / this.ratio * grow, sheet.ch / this.ratio * grow);
  };

  // The box around one car, on whole pixels so redrawing it leaves no seam.
  Yard.prototype.box = function (car) {
    var row = this.rows[car.row], pad = row.w * 0.12 + 3, ratio = this.ratio;
    return {
      left: Math.floor((car.x - pad) * ratio) / ratio, right: Math.ceil((car.x + row.w + pad) * ratio) / ratio,
      top: Math.floor((row.y - row.w * 0.52 - pad) * ratio) / ratio, bottom: Math.ceil((row.y + pad) * ratio) / ratio
    };
  };

  // Draws everything, or only what's inside the given boxes.
  Yard.prototype.draw = function (boxes) {
    if (!this.rows.length) return;
    var c = this.ctx, look = this.look, tones = look.tones.length, self = this, r, i;
    c.save();
    c.scale(this.ratio, this.ratio);
    if (boxes) {
      c.beginPath();
      boxes.forEach(function (box) { c.rect(box.left, box.top, box.right - box.left, box.bottom - box.top); });
      c.clip();
    }
    c.clearRect(0, 0, this.w, this.h);
    c.drawImage(this.back, 0, 0, this.back.width / this.ratio, this.back.height / this.ratio);

    var specks = new Path2D();
    this.active.forEach(function (car) {
      var row = self.rows[car.row];
      if (row.small && car.glow > 0.5) self.speck(specks, car.x, row.y, Math.max(row.w, 2.2));
    });
    c.fillStyle = look.lit; c.fill(specks);

    for (r = this.rows.length - 1; r >= 0; r--) {
      var row = this.rows[r];
      if (row.small) continue;
      for (i = row.from; i < row.to; i++) {
        var car = this.cars[i];
        if (boxes && !this.touches(car, row, boxes)) continue;
        if (car.glow < 1) this.stamp(car.tone % tones, car, row, 1);
        if (car.glow > 0) this.stamp(LIT, car, row, car.glow);
      }
    }
    c.restore();
  };

  Yard.prototype.touches = function (car, row, boxes) {
    var pad = row.w * 0.12 + 3;
    return boxes.some(function (box) {
      return car.x - pad < box.right && car.x + row.w + pad > box.left && row.y - row.w * 0.52 - pad < box.bottom && row.y + pad > box.top;
    });
  };

  /* Light up `count` cars. The same seed always picks the same cars. A few
     are always near the front, so a small count still shows. */
  Yard.prototype.light = function (count, seed) {
    this.wanted = { count: count, seed: seed || 'one' };
    var next = random(hash(String(this.wanted.seed))), cars = this.cars, picked = {}, list = [], self = this;
    count = Math.min(count, cars.length);
    if (!cars.length) return;   // not drawn yet: begin() comes back for it
    var add = function (index) { if (!picked[index]) { picked[index] = 1; list.push(index); return true; } };
    var near = this.rows.filter(function (row, i) { return i > 0 && row.w > 34; });
    var close = Math.min(count, Math.max(1, Math.round(count * 0.04) + 2));
    var keep = (this.w > 900 && this.el.dataset.keep || '0 1').split(' ');
    var tries = 0;
    // The page may know that some of the cars you can see belong in the count.
    if (this.known) this.known(this.wanted.seed).forEach(function (index) { if (list.length < count) add(index); });
    while (near.length && list.length < close && tries++ < 400) {
      var row = near[Math.floor(next() * near.length)];
      var index = row.from + Math.floor(next() * (row.to - row.from));
      var car = cars[index];
      if (car && car.x > self.w * keep[0] + row.w * 0.2 && car.x + row.w < self.w * keep[1] - row.w * 0.2) add(index);
    }
    while (list.length < count) add(Math.floor(next() * cars.length));
    this.show(list);
  };

  /* Light up one car, somewhere in the middle of the picture, and say which
     one and where: {car, x, y}, with x, y at the top of its roof. */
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
    return { car: best.i, x: found.x + row.w * 0.38, y: row.y - CAR_H * row.w / CAR_W };
  };

  Yard.prototype.dress = function (look) {
    if (this.look === LOOKS[look]) return;
    this.look = LOOKS[look];
    this.paint();
    this.draw();
  };
  Yard.prototype.relight = function () { if (this.wanted) this.light(this.wanted.count, this.wanted.seed); };

  Yard.prototype.show = function (list) {
    var goals = {}, self = this, start = null, from = this.from;
    this.from = null;
    list.forEach(function (i) { goals[i] = 1; });
    this.active = this.cars.filter(function (car, i) {
      car.goal = goals[i] ? 1 : 0;
      car.start = car.glow;
      // It sweeps left to right, or spreads out from the car you clicked.
      car.wait = !car.goal ? 0 : from ? Math.hypot(car.x - from.x, (self.rows[car.row].y - from.y) * 2.4) * 0.62 : (car.x / self.w) * 420;
      return car.goal || car.glow;
    });
    // With only a few cars changing, redraw just the spots they're in.
    var boxes = this.active.length < 15 ? this.active.map(this.box, this) : null;
    cancelAnimationFrame(this.frame);
    if (this.live && (this.live.running || !boxes)) this.live.wake();
    if (this.still || document.hidden) {
      this.active.forEach(function (car) { car.glow = car.goal; });
      this.draw(boxes);
      return;
    }
    var tick = function (now) {
      if (start === null) start = now;
      var busy = false, t = now - start;
      self.active.forEach(function (car) {
        if (car.glow === car.goal) return;
        var p = Math.max(0, Math.min(1, (t - car.wait) / (car.goal ? 260 : 200)));
        car.glow = p >= 1 ? car.goal : car.start + (car.goal - car.start) * p;
        if (p < 1) busy = true;
      });
      self.draw(boxes);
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
