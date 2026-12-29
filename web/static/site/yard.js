/* The yard picture: one car for every vehicle in inventory, each in its own
   shape (see cars.js). Cars light up to show a search, a watch, or a find.

   <div class="yard" data-yard data-cars="sedan 3030, pickup 1116" data-lit="pickup 49"></div>

   data-cars   every car in the yards, counted by shape
   data-lit    the ones to light up once it's drawn. "1" is any one car.
   data-keep   "0 0.55" keeps the nearest lit cars in that part of the width,
               where a form or a card doesn't cover them
   data-look   dusk (default), orange, or paper

   Each element gets a `yard` object: light(cars, seed), spot(turn), and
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
      wheel: '#090A0A', glass: '#000000', lit: '#FF6B1A', litRim: '#FFB68A', litGlass: '#24150D', litWheel: '#0D0E0E'
    },
    orange: {
      sky: ['rgba(255,107,26,0)', '#FF6B1A', '#FF6B1A'],
      ground: '#FF6B1A', far: '#DB540F', rim: null, shadow: 'rgba(120,40,0,.45)',
      tones: ['#16181A', '#1E2123', '#101112', '#272B2D', '#1A1614'],
      wheel: '#0B0C0C', glass: '#A8481A', lit: '#F6F2EA', litRim: '#FFFFFF', litGlass: '#2A2521', litWheel: '#0D0E0E'
    },
    paper: {
      sky: ['rgba(244,241,235,0)', 'rgba(244,241,235,0)', '#DDD6C9'],
      ground: '#E7E1D6', far: '#C9C1B3', rim: null, shadow: 'rgba(40,34,24,.22)',
      tones: ['#3A3F43', '#2B2F32', '#50565A', '#646A6E', '#473F3A'],
      wheel: '#191B1D', glass: '#E7E1D6', lit: '#FF6B1A', litRim: '#FF9A61', litGlass: '#2A1911', litWheel: '#0D0E0E'
    }
  };

  var CARS = window.YardCars, GROUND = 158.5;
  var CAR_W = 316.6;  // a row's width is the logo car's. The others are drawn to the same scale.
  var WIDEST = 344, TALLEST = 181;
  var GAP = 1.1;      // one car's slot, in car widths
  var STEP = 0.345;   // how far the next row back sits, in car widths
  var SMALL = 5;      // cars narrower than this are specks
  var LIT = 'lit';
  // For the error page, which can't ask the database.
  var USUAL = 'sedan 2900, suv 1350, pickup 1250, crossover 900, minivan 650, fullsize 400, hatch 350, wagon 150, coupe 150, van 120, beetle 40, jeep 40';

  // "pickup 49, van 3" to {pickup: 49, van: 3}. A plain "49" stays a number.
  function counts(text) {
    if (!isNaN(text)) return +text;
    var by = {};
    text.split(', ').forEach(function (part) { part = part.split(' '); if (CARS[part[0]]) by[part[0]] = +part[1]; });
    return by;
  }
  // One card for every car in the yards, shuffled the same way every time.
  function deck(by) {
    var cards = [];
    for (var kind in by) for (var i = 0; i < by[kind]; i++) cards.push(kind);
    return shuffle(cards, random(11)).slice(0, 40000);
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
  function shuffle(list, next) {
    for (var i = list.length - 1; i > 0; i--) { var j = Math.floor(next() * (i + 1)), one = list[i]; list[i] = list[j]; list[j] = one; }
    return list;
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
    this.kinds = deck(counts(el.dataset.cars || USUAL));
    this.canvas = document.createElement('canvas');
    this.canvas.setAttribute('aria-hidden', 'true');
    el.appendChild(this.canvas);
    this.still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    this.rows = []; this.cars = []; this.active = [];
    this.wanted = { cars: counts(el.dataset.lit || '0'), seed: el.dataset.seed || 'one' };
    var self = this, width, timer;
    function begin() {
      width = self.el.clientWidth;
      self.build();
      self.draw();
      self.relight();
      self.canvas.classList.add('drawn');
      self.el.dispatchEvent(new CustomEvent('yard:rebuilt'));
    }
    // The words on the page go first. The picture is drawn right after them,
    // or when it's about to scroll into view.
    if ('IntersectionObserver' in window) {
      new IntersectionObserver(function (entries, watching) {
        if (!entries.some(function (entry) { return entry.isIntersecting; })) return;
        watching.disconnect();
        setTimeout(begin, 0);
      }, { rootMargin: '800px 0px' }).observe(el);
    } else requestAnimationFrame(function () { setTimeout(begin, 0); });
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
    if (!w || !h || !this.kinds.length) return;

    var front = Math.max(84, Math.min(178, w * 0.118));
    var horizon = this.horizon = h * (parseFloat(this.el.dataset.horizon) || 0.3);
    var base = h - front * 0.05;
    var ground = base - horizon - 2;
    var total = this.kinds.length;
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
        this.cars.push({ row: i, x: cx, kind: this.kinds[this.cars.length], tone: tone, glow: 0, goal: 0, wait: 0 });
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
    // Every sheet gets filled before anything is stamped from it. Taking turns is slow.
    this.cars.forEach(function (car) { var row = self.rows[car.row]; if (!row.small) self.cell(row.sheet, car.kind, car.tone % tones); });
  };

  // A car at the back: a sliver for the body, and another for the roof.
  Yard.prototype.speck = function (path, x, y, size) {
    path.rect(x, y - size * 0.46, size * 0.94, Math.max(size * 0.3, 0.5));
    if (size > 2.4) path.rect(x + size * 0.14, y - size * 0.6, size * 0.5, size * 0.18);
  };

  /* Nearby cars are drawn once on a sheet, then stamped from it. Each shape
     gets a cell in each color the first time it's needed. */
  Yard.prototype.openSheet = function (sheet) {
    var scale = sheet.scale = sheet.w / CAR_W, pad = Math.ceil(sheet.w * 0.1) + 2;
    sheet.cw = Math.ceil((WIDEST * scale + pad * 2) * this.ratio);
    sheet.ch = Math.ceil((TALLEST * scale + pad * 2) * this.ratio);
    sheet.base = pad + TALLEST * scale;   // from the top of a cell to the ground
    sheet.cells = {};
    sheet.full = 0;
    return sheet;
  };

  Yard.prototype.cell = function (sheet, kind, tone) {
    if (!sheet.cells) this.openSheet(sheet);
    var cell = sheet.cells[kind + tone];
    if (cell) return cell;
    var across = sheet.w > 60 ? 4 : 10, spot = sheet.full++ % (across * 3), car = CARS[kind], scale = this.ratio * sheet.scale;
    if (!spot) {
      sheet.page = document.createElement('canvas');
      sheet.page.width = sheet.cw * across; sheet.page.height = sheet.ch * 3;
    }
    cell = sheet.cells[kind + tone] = { page: sheet.page, x: spot % across * sheet.cw, y: Math.floor(spot / across) * sheet.ch };
    var g = sheet.page.getContext('2d');
    g.setTransform(scale, 0, 0, scale, cell.x + sheet.cw / 2 - car.wide / 2 * scale, cell.y + sheet.base * this.ratio - GROUND * scale);
    if (sheet.paint) sheet.paint(g, car, tone, sheet); else this.plainCar(g, car, tone, sheet);
    return cell;
  };

  Yard.prototype.plainCar = function (g, car, tone, sheet) {
    var look = this.look, w = sheet.w, lit = tone === LIT, color = look.tones[tone], far = look.far;
    var rim = lit ? look.litRim : (look.rim ? mix(look.rim, color, 0.35) : null);
    if (w > 12) {
      g.fillStyle = lit && look.rim ? 'rgba(255,107,26,.32)' : look.shadow;
      g.beginPath(); g.ellipse(car.wide / 2, GROUND - 6, car.wide * 0.53, 13, 0, 0, 7); g.fill();
    }
    g.lineWidth = 3;
    if (rim && w > 16) {
      g.save(); g.translate(0, -1.15 / sheet.scale); g.fillStyle = g.strokeStyle = rim; g.fill(car.body);
      if (car.rack) g.stroke(car.rack);
      g.restore();
    }
    var wheel = lit ? look.litWheel : mix(look.wheel, far, sheet.depth * 0.85);
    if (car.spare) { g.fillStyle = wheel; g.fill(car.spare); }
    g.fillStyle = g.strokeStyle = lit ? look.lit : mix(color, far, sheet.depth);
    g.fill(car.body);
    if (car.rack) g.stroke(car.rack);
    g.fillStyle = lit ? look.litGlass : w > 12 ? mix(color, look.glass, 0.5) : mix(color, far, sheet.depth * 0.6);
    g.fill(car.panes);
    g.fillStyle = wheel; g.fill(car.tires);
  };

  // Stamp a car with the middle of its wheels on x, y. Widths are a logo car's.
  Yard.prototype.place = function (c, sheet, kind, tone, x, y, width, alpha) {
    var cell = this.cell(sheet, kind, tone), grow = width / sheet.w, wide = sheet.cw / this.ratio * grow;
    c.globalAlpha = alpha;
    c.drawImage(cell.page, cell.x, cell.y, sheet.cw, sheet.ch, x - wide / 2, y - sheet.base * grow, wide, sheet.ch / this.ratio * grow);
  };

  Yard.prototype.stamp = function (tone, car, row, alpha) {
    this.place(this.ctx, row.sheet, car.kind, tone, car.x + row.w / 2, row.y, row.w, alpha);
  };

  // The box around one car, on whole pixels so redrawing it leaves no seam.
  Yard.prototype.box = function (car) {
    var row = this.rows[car.row], pad = row.w * 0.12 + 3, ratio = this.ratio;
    return {
      left: Math.floor((car.x - pad) * ratio) / ratio, right: Math.ceil((car.x + row.w + pad) * ratio) / ratio,
      top: Math.floor((row.y - row.w * 0.58 - pad) * ratio) / ratio, bottom: Math.ceil((row.y + pad) * ratio) / ratio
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
      return car.x - pad < box.right && car.x + row.w + pad > box.left && row.y - row.w * 0.58 - pad < box.bottom && row.y + pad > box.top;
    });
  };

  /* Light up some cars: light(49) for any 49, or light({pickup: 49}) for 49
     pickups. The same seed always picks the same ones. A few are always near
     the front, so a small count still shows. */
  Yard.prototype.light = function (wanted, seed) {
    this.wanted = { cars: wanted, seed: seed || 'one' };
    var cars = this.cars, left = {}, any = typeof wanted === 'number', count = 0, self = this;
    if (!cars.length) return;   // not drawn yet: begin() comes back for it
    if (any) count = wanted; else Object.keys(wanted).forEach(function (kind) { count += left[kind] = wanted[kind]; });
    count = Math.min(count, cars.length);
    var next = random(hash(String(this.wanted.seed))), picked = {}, list = [];
    function add(index) {
      var kind = cars[index].kind;
      if (picked[index] || list.length >= count || !(any || left[kind])) return;
      picked[index] = 1;
      left[kind]--;
      list.push(index);
    }
    // The page may know that some of the cars you can see belong in the count.
    if (this.known) this.known(this.wanted.seed).forEach(add);

    var keep = (this.w > 900 && this.el.dataset.keep || '0 1').split(' '), front = [], near = Math.max(34, this.rows[0].w * 0.42);
    this.rows.forEach(function (row, i) {
      if (i > 0 && row.w > near) for (var c = row.from; c < row.to; c++) {
        if (cars[c].x > self.w * keep[0] + row.w * 0.2 && cars[c].x + row.w < self.w * keep[1] - row.w * 0.2) front.push(c);
      }
    });
    shuffle(front, next);
    var close = Math.min(count, Math.max(2 + Math.round(Math.sqrt(count) / 3), Math.round(front.length * count / cars.length)));
    front.forEach(function (index) { if (list.length < close) add(index); });
    // Too few like it up front? Then some trade places with cars at the back.
    Object.keys(any ? {} : left).forEach(function (kind) {
      front.forEach(function (index) { if (left[kind] && list.length < close && !picked[index]) { self.trade(index, kind); add(index); } });
    });
    for (var i = 0, all = shuffle(cars.map(function (car, index) { return index; }), next); i < all.length && list.length < count; i++) add(all[i]);
    this.show(list);
  };

  // Swap a car's shape with one like `kind` that's too far off to make out.
  Yard.prototype.trade = function (index, kind) {
    var car = this.cars[index];
    for (var i = this.cars.length - 1; i > index && this.rows[this.cars[i].row].w < 12; i--) {
      if (this.cars[i].kind === kind) { this.cars[i].kind = car.kind; break; }
    }
    car.kind = kind;
  };

  /* Light up one car, somewhere in the middle of the picture, and say which
     one and where: {car, x, y}, with x, y at the top of its roof. */
  Yard.prototype.spot = function (turn, range, kind) {
    range = range || [0.55, 0.9];
    var goal = this.w * (range[0] + (range[1] - range[0]) * ((turn * 0.618) % 1)), cars = this.cars, best = null, any = null;
    for (var step = 0; step < 3; step++) {   // rows 2, 3, and 4, starting with a different one each time
      var row = this.rows[Math.min(2 + (turn + step) % 3, this.rows.length - 1)];
      if (!row) return null;
      for (var i = row.from; i < row.to; i++) {
        var gap = Math.abs(cars[i].x + row.w / 2 - goal);
        if (cars[i].x < 8 || cars[i].x + row.w > this.w - 8) continue;
        if (!any || gap < any.gap) any = { i: i, gap: gap };
        if ((!kind || cars[i].kind === kind) && gap < this.w * 0.16 && (!best || gap < best.gap)) best = { i: i, gap: gap };
      }
    }
    if (!best && !any) return null;
    if (!best) { best = any; if (kind) this.trade(best.i, kind); }
    this.wanted = null;
    this.show([best.i]);
    var car = cars[best.i], place = this.rows[car.row], roof = this.roof(car.kind, place.w);
    return { car: best.i, x: car.x + place.w / 2 + roof.x, y: place.y - roof.y };
  };

  // Where the top of a car's roof is, from the middle of its wheels.
  Yard.prototype.roof = function (kind, width) {
    var car = CARS[kind], scale = width / CAR_W;
    return { x: (car.roof[0] - car.wide / 2) * scale, y: (GROUND - car.roof[1]) * scale };
  };

  Yard.prototype.dress = function (look) {
    if (this.look === LOOKS[look]) return;
    this.look = LOOKS[look];
    this.paint();
    this.draw();
  };
  Yard.prototype.relight = function () { if (this.wanted) this.light(this.wanted.cars, this.wanted.seed); };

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
    if (!window.Path2D || !CARS) return null;
    return (el.yard = new Yard(el));
  };
  document.querySelectorAll('[data-yard]').forEach(window.YardPicture);
})();
