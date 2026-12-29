/* The yard picture, answering your cursor or finger. Home page only.

   A light follows the pointer across the yard. Cars in it show their paint
   and make room, and the one you point at rises and turns its headlights on.

     var live = YardLive(yard, area, sign);   // area: the element to watch
     live.press(index);                       // blink a car, like a key fob

   The yard's element gets an event when something happens:
     yard:point  {car, touch}   pointing at this car now (-1 for none)
     yard:press  {car, touch}   clicked it, or tapped it a second time

   Everything rides on springs, so it can turn around at any moment, and
   nothing runs while nothing moves. */
(function () {
  'use strict';

  var CAR_W = 316.6, CAR_H = 158.5, LIT = 9;
  var NEAR = 12;                  // rows of cars narrower than this are scenery
  var POINT = 15;                 // the smallest car you can point at
  var SHEETS = [54, 124, 252];    // widths the painted cars are drawn at

  // What the light shows: one paint for each tone in yard.js, in its order.
  var PAINT = {
    dusk: {
      cars: ['#5E676C', '#8A9296', '#3B4246', '#A9AFB1', '#C9CCCB', '#6E3F33', '#3F5D78', '#8A3A2E', '#55694F'],
      glass: ['#4C5C64', '#12181B'], glow: '255,196,140', lamp: '255,222,170', beam: 0.5
    },
    orange: {
      cars: ['#3C4246', '#54595C', '#2C3033', '#6A6F72', '#4A403B'],
      glass: ['#6B5A50', '#1A1512'], glow: '255,232,200', lamp: '255,246,226', beam: 0.8
    }
  };

  /* ---- Springs ---- */
  // Response is about how long it takes to arrive, in seconds. With no bounce
  // it eases in and stops. With some, it goes a little past first.
  function Spring(x, response, bounce) {
    this.x = this.goal = x;
    this.v = 0;
    this.k = Math.pow(2 * Math.PI / response, 2);
    this.c = 4 * Math.PI * (1 - (bounce || 0)) / response;
  }
  // Moves it along. False once it's within `close` of its goal and at rest.
  Spring.prototype.step = function (dt, close) {
    if (this.x === this.goal && !this.v) return false;
    for (var n = Math.max(1, Math.ceil(dt * 240)), h = dt / n; n > 0; n--) {
      this.v += ((this.goal - this.x) * this.k - this.v * this.c) * h;
      this.x += this.v * h;
    }
    if (Math.abs(this.goal - this.x) > close || Math.abs(this.v) > close * 6) return true;
    this.jump(this.goal);
    return false;
  };
  Spring.prototype.jump = function (x) { this.x = this.goal = x; this.v = 0; };

  // One clock for everything that moves. A thing's step(seconds) moves it,
  // draws it, and returns false once it has come to rest.
  var moving = [], last = null;
  function run(thing) {
    if (moving.indexOf(thing) >= 0) return;
    if (moving.push(thing) === 1) { last = null; requestAnimationFrame(tick); }
  }
  function tick(now) {
    var dt = last === null ? 1 / 60 : Math.min(0.1, Math.max(0.001, (now - last) / 1000));
    last = now;
    moving.slice().forEach(function (thing) { if (!thing.step(dt)) moving.splice(moving.indexOf(thing), 1); });
    if (moving.length) requestAnimationFrame(tick);
  }

  /* ---- Pointing ---- */
  // Follows a mouse or a finger over an element: move(event), then leave().
  // A finger has to rest a moment, tap, or slide sideways, so that scrolling
  // past sets nothing off. What it picked stays for five seconds.
  function watch(area, move, leave) {
    var down = null, waiting = null, idle = null;
    function go(event) { clearTimeout(waiting); waiting = null; move(event); }
    area.addEventListener('pointermove', function (event) {
      if (event.pointerType === 'mouse') move(event);
      else if (down && (!waiting || Math.abs(event.clientX - down.clientX) > 8)) go(event);
    });
    area.addEventListener('pointerdown', function (event) {
      if (event.pointerType === 'mouse') return;
      down = event;
      clearTimeout(idle);
      waiting = setTimeout(function () { go(down); }, 110);
    });
    area.addEventListener('pointerup', function (event) {
      if (event.pointerType === 'mouse') return;
      if (waiting) go(event);
      down = null;
      clearTimeout(idle);
      idle = setTimeout(leave, 5000);
    });
    area.addEventListener('pointercancel', function () { clearTimeout(waiting); waiting = down = null; leave(); });
    area.addEventListener('pointerleave', function (event) { if (event.pointerType === 'mouse') leave(); });
    // Clicking a picture shouldn't select the words near it.
    area.addEventListener('mousedown', function (event) { if (!event.target.closest(WORDS)) event.preventDefault(); });
  }
  var WORDS = 'a, button, input, select, label, form, h1, h2, p';

  /* ---- Drawing helpers ---- */
  function rgb(hex) { return [1, 3, 5].map(function (i) { return parseInt(hex.slice(i, i + 2), 16); }); }
  function mix(a, b, t) {
    var x = rgb(a), y = rgb(b);
    return 'rgb(' + x.map(function (v, i) { return Math.round(v + (y[i] - v) * t); }).join(',') + ')';
  }
  function smooth(a, b, t) { t = Math.max(0, Math.min(1, (t - a) / (b - a))); return t * t * (3 - 2 * t); }
  // One box around two, on whole pixels so that redrawing it leaves no seam.
  function around(a, b, ratio) {
    function down(n) { return Math.floor(n * ratio + 0.001) / ratio; }
    function up(n) { return Math.ceil(n * ratio - 0.001) / ratio; }
    return { left: down(Math.min(a.left, b.left)), right: up(Math.max(a.right, b.right)), top: down(Math.min(a.top, b.top)), bottom: up(Math.max(a.bottom, b.bottom)) };
  }
  function sheet(width, height) {
    var canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(width));
    canvas.height = Math.max(1, Math.round(height));
    return canvas;
  }
  // Light, kept as a picture so it's cheap to draw every frame.
  function glow(color, stops) {
    var canvas = sheet(256, 256), g = canvas.getContext('2d'), fade = g.createRadialGradient(128, 128, 0, 128, 128, 128);
    stops.forEach(function (stop) { fade.addColorStop(stop[0], 'rgba(' + color + ',' + stop[1] + ')'); });
    g.fillStyle = fade;
    g.fillRect(0, 0, 256, 256);
    return canvas;
  }
  function beam(color) {   // widens and fades as it goes, with no hard edge
    var canvas = sheet(240, 120), g = canvas.getContext('2d'), image = g.createImageData(240, 120), parts = color.split(',');
    for (var i = 0; i < image.data.length; i += 4) {
      var u = (i / 4 % 240) / 240, v = (Math.floor(i / 960) - 60) / (5 + 46 * u);
      image.data[i] = parts[0]; image.data[i + 1] = parts[1]; image.data[i + 2] = parts[2];
      image.data[i + 3] = 255 * Math.pow(1 - u, 1.7) * Math.exp(-3 * v * v) * smooth(0, 0.04, u);
    }
    g.putImageData(image, 0, 0);
    return canvas;
  }

  /* ---- The yard ---- */
  function Live(yard, area, sign) {
    var self = this, el = this.el = yard.el, plain = yard.draw;
    this.yard = yard; this.area = area; this.sign = sign;
    this.colors = PAINT[el.dataset.look] || PAINT.dusk;
    this.still = yard.still;
    this.power = new Spring(0, 0.6);
    this.lightX = new Spring(0, 0.46); this.lightY = new Spring(0, 0.46);
    this.lensX = new Spring(0, 0.2); this.lensY = new Spring(0, 0.2);
    this.leanX = new Spring(0, 0.95); this.leanY = new Spring(0, 0.95);
    this.lifts = {};   // how far each car has risen, 0 to 1
    this.at = this.was = -1;

    // While this is drawing, the yard keeps its hands off the canvas.
    yard.draw = function (boxes) { if (!self.running) plain.call(yard, boxes); };
    this.plain = function () { plain.call(yard); };
    el.addEventListener('yard:rebuilt', function () {
      self.ready = self.running = false; self.sheets = null; self.at = self.was = -1; self.lifts = {}; self.power.jump(0);
      self.warm();
    });

    area.addEventListener('pointerdown', function () { self.was = self.at; });
    watch(area, function (event) {
      // A tap on the sign counts as a tap on its car.
      if (event.pointerType === 'mouse' || self.at < 0 || !self.sign.covers(event)) self.move(event);
    }, function () { self.leave(); });
    area.addEventListener('click', function (event) {
      if (self.at < 0 || !self.over(event)) return;
      if (!self.touch || self.was === self.at) self.tell('yard:press');
    });
  }

  Live.prototype.tell = function (name) { this.el.dispatchEvent(new CustomEvent(name, { detail: { car: this.at, touch: this.touch } })); };

  // Is it on the picture, and not on something in front of the picture?
  Live.prototype.over = function (event) {
    var box = this.box = this.el.getBoundingClientRect();
    return event.clientY > box.top && event.clientY < box.bottom && !event.target.closest(WORDS);
  };

  Live.prototype.move = function (event) {
    if (!this.yard.rows.length) return;
    this.touch = event.pointerType !== 'mouse';
    if (!this.over(event)) { this.leave(); return; }
    if (!this.ready) this.prepare();
    var x = event.clientX - this.box.left, y = event.clientY - this.box.top;
    if (this.power.x < 0.03) {   // it fades in where you are, not where you were
      this.lightX.jump(x); this.lightY.jump(y); this.lensX.jump(x); this.lensY.jump(y);
    }
    this.power.goal = 1;
    this.lightX.goal = this.lensX.goal = x;
    this.lightY.goal = this.lensY.goal = y;
    if (!this.still && !this.calm) {
      this.leanX.goal = (0.5 - x / this.yard.w) * 34;
      this.leanY.goal = (0.5 - y / this.yard.h) * 10;
    }
    this.point(this.find(x, y));
    this.wake();
  };

  Live.prototype.leave = function () {
    if (!this.power.goal) return;
    this.power.goal = this.leanX.goal = this.leanY.goal = 0;
    this.point(-1);
    this.wake();
  };

  Live.prototype.point = function (index) {
    if (index === this.at) return;
    if (this.lifts[this.at]) this.lifts[this.at].goal = 0;
    this.at = index;
    if (index >= 0) {
      if (!this.lifts[index]) this.lifts[index] = new Spring(0, 0.42, 0.3);
      this.lifts[index].goal = 1;
    }
    this.area.classList.toggle('on-car', index >= 0);
    this.tell('yard:point');
  };

  // The car at x, y. Front rows go first, because they're in front.
  Live.prototype.find = function (x, y) {
    var rows = this.yard.rows, cars = this.yard.cars, best = -1, near = 1;
    for (var r = 0; r < rows.length && rows[r].w >= POINT; r++) {
      var row = rows[r], share = row.w / rows[0].w, base = row.y + this.leanY.goal * share, middle = x - this.leanX.goal * share - row.w / 2;
      if (y > base + 4 || y < base - row.w * 0.52) continue;
      for (var i = row.from; i < row.to; i++) {
        var gap = Math.abs(cars[i].x - middle) / row.w;
        if (gap < 0.56) return i;
        if (gap < near) { near = gap; best = i; }
      }
    }
    return best;
  };

  // Gets everything drawn ahead of time, a little at a time, so the first
  // touch doesn't stutter.
  Live.prototype.warm = function () {
    var self = this;
    clearTimeout(this.warming);
    this.warming = setTimeout(function () {
      if (self.ready || !self.yard.rows.length) return;
      if (self.sheet()) self.warm(); else self.prepare();
    }, this.sheets ? 30 : 800);
  };
  // Paints the next sheet of cars. False when they're all done.
  Live.prototype.sheet = function () {
    var tones = this.colors.cars.length;
    this.sheets = this.sheets || SHEETS.map(function (width) { return { w: width }; });
    var next = this.sheets.filter(function (s) { return !s.canvas; })[0];
    if (!next) return false;
    for (var i = 0; i <= tones; i++) this.cell(next, i < tones ? i : LIT);
    return true;
  };

  // What every frame starts from, drawn once: the back rows as they are, and
  // the same rows with the light on them.
  Live.prototype.prepare = function () {
    var yard = this.yard, rows = yard.rows, ratio = yard.ratio, colors = this.colors, tones = colors.cars.length, own = yard.ctx;
    while (this.sheet());
    this.reach = Math.max(150, Math.min(290, yard.w * 0.17));
    this.near = rows.length - 1;
    while (this.near > 0 && rows[this.near].w < NEAR) this.near--;
    this.top = Math.floor(yard.horizon - 4);

    this.deep = sheet(yard.canvas.width, yard.canvas.height);
    this.bright = sheet(yard.canvas.width, (rows[Math.min(this.near + 1, rows.length - 1)].y + 2 - this.top) * ratio);
    this.mask = sheet(this.reach * 2 * ratio, this.bright.height);
    var c = this.deep.getContext('2d'), b = this.bright.getContext('2d');
    c.drawImage(yard.back, 0, 0);
    c.scale(ratio, ratio); b.scale(ratio, ratio); b.translate(0, -this.top);
    yard.ctx = c;
    for (var r = rows.length - 1; r > this.near; r--) {
      var row = rows[r], specks = [];
      for (var i = row.from; i < row.to; i++) {
        var car = yard.cars[i], tone = car.tone % tones;
        if (row.small) { yard.speck(specks[tone] || (specks[tone] = new Path2D()), car.x, row.y, row.w); continue; }
        yard.stamp(tone, car, row, 1);
        this.place(b, this.sheets[0], tone, car.x + row.w / 2, row.y, row.w, 1);
      }
      specks.forEach(function (some, tone) { b.fillStyle = colors.cars[tone]; b.fill(some); });
    }
    yard.ctx = own;

    if (!this.halo) {
      this.halo = glow(colors.glow, [[0, 0.34], [0.35, 0.2], [0.7, 0.05], [1, 0]]);
      this.hole = glow('0,0,0', [[0, 1], [0.35, 0.92], [0.7, 0.35], [1, 0]]);
      this.lamp = glow(colors.lamp, [[0, 1], [0.1, 0.8], [0.28, 0.2], [1, 0]]);
      this.beam = beam(colors.lamp);
    }
    this.ready = true;
  };

  // One painted car. It's in the light, so there's more of it to see than on
  // the plain sheets in yard.js.
  Live.prototype.cell = function (s, cell) {
    var yard = this.yard, look = yard.look, colors = this.colors, car = window.YardPicture.car, lit = cell === LIT;
    var color = lit ? look.lit : colors.cars[cell], fine = s.w > 60;
    if (!s.canvas) yard.openSheet(s);
    s.done[cell] = true;
    var g = s.pen, ratio = yard.ratio, fade;
    g.setTransform(ratio * s.scale, 0, 0, ratio * s.scale, (cell % 5) * s.cw + s.pad * ratio, Math.floor(cell / 5) * s.ch + s.pad * ratio);
    function shape(fill, points) {
      g.fillStyle = fill;
      g.beginPath();
      points.forEach(function (point) { g.lineTo(point[0], point[1]); });
      g.fill();
    }
    function round(fill, x, y, rx, ry, turn) { g.fillStyle = fill; g.beginPath(); g.ellipse(x, y, rx, ry, turn || 0, 0, 7); g.fill(); }

    round('rgba(0,0,0,.5)', CAR_W / 2, CAR_H - 6, CAR_W * 0.52, 12);
    // The edge of its roof and hood, catching the light.
    g.save(); g.translate(0, -1.2 / s.scale); g.fillStyle = mix(color, '#FFFFFF', 0.62); g.fill(car.body, 'evenodd'); g.restore();
    // Wheel wells
    [64.2, 253.6].forEach(function (x) { g.fillStyle = '#0A0B0B'; g.beginPath(); g.ellipse(x, 124, 40, 38, 0, Math.PI, 0); g.fill(); });
    // Windows, with the sky slanting across them
    fade = g.createLinearGradient(0, 15, 0, 48);
    fade.addColorStop(0, colors.glass[0]); fade.addColorStop(1, colors.glass[1]);
    shape(fade, [[27, 49], [60, 13], [188, 13], [219, 49]]);
    if (fine) {
      shape('rgba(255,255,255,.13)', [[78, 49], [100, 13], [116, 13], [94, 49]]);
      shape('rgba(255,255,255,.13)', [[160, 49], [178, 13], [186, 13], [168, 49]]);
    }
    fade = g.createLinearGradient(0, 0, 0, 124);
    fade.addColorStop(0, mix(color, '#FFFFFF', 0.2)); fade.addColorStop(0.42, color);
    fade.addColorStop(0.6, mix(color, '#000000', 0.1)); fade.addColorStop(1, mix(color, '#000000', 0.46));
    g.fillStyle = fade; g.fill(car.body, 'evenodd');
    if (fine) {   // the crease along its side, the doors, and their handles
      g.lineWidth = 1.6; g.strokeStyle = 'rgba(255,255,255,.22)';
      g.beginPath(); g.moveTo(7, 66); g.quadraticCurveTo(150, 60, 292, 69); g.stroke();
      g.strokeStyle = 'rgba(0,0,0,.28)';
      g.beginPath(); g.moveTo(127, 50); g.lineTo(127, 119); g.moveTo(222, 52); g.quadraticCurveTo(219, 84, 207, 104); g.stroke();
      g.lineWidth = 3; g.beginPath(); g.moveTo(134, 74); g.lineTo(150, 73.6); g.moveTo(96, 74.4); g.lineTo(112, 74); g.stroke();
    }
    g.fillStyle = '#0C0D0E'; g.fill(car.wheels);
    [64.2, 253.6].forEach(function (x) { round('#8E969A', x, 129, 14.5, 14.5); round('#33383B', x, 129, 9, 9); round('#8E969A', x, 129, 3.4, 3.4); });
    round(lit ? '#FFF3DC' : '#DDE3E4', 303, 72, 9.5, 5, 0.72);
    round(lit ? '#A51C0E' : '#7E2A20', 4.6, 72, 3, 9);
  };

  // Draw one car with its wheels on x, y. x is its middle.
  Live.prototype.place = function (c, s, cell, x, y, width, alpha) {
    var grow = width / s.w, ratio = this.yard.ratio;
    c.globalAlpha = alpha;
    c.drawImage(s.canvas, (cell % 5) * s.cw, Math.floor(cell / 5) * s.ch, s.cw, s.ch,
      x - width / 2 - s.pad * grow, y - (s.pad + CAR_H * s.scale) * grow, s.cw / ratio * grow, s.ch / ratio * grow);
  };

  Live.prototype.wake = function () {
    if (!this.ready) return;
    this.running = true;
    run(this);
  };

  Live.prototype.step = function (dt) {
    if (!this.ready) return false;   // the picture was rebuilt under us
    var busy = false, self = this;
    // On a computer that can't keep up, the yard stops leaning, and only the
    // part near the light gets redrawn.
    this.late = Math.max(0, (this.late || 0) + (dt > 0.03 ? 1 : -0.5));
    if (this.late > 8 && !this.calm) { this.calm = true; this.leanX.jump(0); this.leanY.jump(0); this.drawn = null; }
    function go(spring, close) { if (self.still) spring.jump(spring.goal); else if (spring.step(dt, close)) busy = true; }
    go(this.power, 0.004);
    go(this.lightX, 0.3); go(this.lightY, 0.3);
    go(this.lensX, 0.1); go(this.lensY, 0.1);
    go(this.leanX, 0.05); go(this.leanY, 0.05);
    Object.keys(this.lifts).forEach(function (index) {
      var lift = self.lifts[index];
      go(lift, 0.004);
      if (!lift.goal && !lift.x) delete self.lifts[index];
    });
    if (this.blink && (this.blink.t += dt) > 0.6) this.blink = null;
    this.lighting = this.yard.active.some(function (car) { return car.glow !== car.goal; });
    busy = busy || !!this.blink || this.lighting;
    if (!busy && !this.power.goal) { this.running = false; this.plain(); } else this.paint();
    if (this.roof) this.sign.follow(this.roof.x, this.roof.y, this.roof.ground);
    return busy;
  };

  // Lock beep: the lamps flash twice and the car hops.
  Live.prototype.press = function (index) {
    if (this.still) return;
    this.blink = { car: index, t: 0 };
    if (this.lifts[index]) this.lifts[index].v += 5;
    this.wake();
  };

  Live.prototype.paint = function () {
    var yard = this.yard, c = yard.ctx, w = yard.w, h = yard.h, ratio = yard.ratio, rows = yard.rows, self = this;
    var p = this.power.x, lens = this.still ? 0 : p, lightX = this.lightX.x, lightY = this.lightY.x, reach = this.reach;
    this.roof = null;

    // What changes is near the light or a risen car, unless cars are lighting up.
    var here = null, only = null;
    if (this.calm && !this.lighting) {
      here = { left: Math.min(lightX, this.lensX.x) - reach * 1.4, right: Math.max(lightX, this.lensX.x) + reach * 1.9, top: Math.min(lightY, this.lensY.x) - reach, bottom: Math.max(lightY, this.lensY.x) + reach };
      Object.keys(this.lifts).forEach(function (index) {
        var car = yard.cars[index], row = rows[car.row];
        here = around(here, { left: car.x - row.w, right: car.x + row.w * 3, top: row.y - row.w * 1.2, bottom: row.y + row.w * 0.3 }, ratio);
      });
      if (this.drawn) only = around(here, this.drawn, ratio);
    }
    this.drawn = here;
    c.save();
    c.setTransform(ratio, 0, 0, ratio, 0, 0);
    if (only) { c.beginPath(); c.rect(only.left, only.top, only.right - only.left, only.bottom - only.top); c.clip(); }
    c.globalAlpha = 1;
    c.clearRect(0, 0, w, h);
    c.drawImage(this.deep, 0, 0, w, h);
    if (p > 0.005) {
      // The light on the ground, then on the cars too far off to move.
      c.save();
      c.beginPath(); c.rect(0, yard.horizon, w, h); c.clip();
      c.globalCompositeOperation = 'lighter'; c.globalAlpha = Math.min(1, p);
      c.drawImage(this.halo, lightX - reach * 1.35, lightY - reach * 0.8, reach * 2.7, reach * 1.6);
      c.restore();
      if (lightY - reach < this.top + this.bright.height / ratio) {
        var m = this.mask.getContext('2d');
        m.globalCompositeOperation = 'copy';
        m.drawImage(this.bright, (reach - lightX) * ratio, 0);
        m.globalCompositeOperation = 'destination-in';
        m.drawImage(this.hole, 0, (lightY - reach * 0.8 - this.top) * ratio, this.mask.width, reach * 1.6 * ratio);
        c.globalAlpha = Math.min(1, p);
        c.drawImage(this.mask, lightX - reach, this.top, this.mask.width / ratio, this.mask.height / ratio);
      }
    }

    // Lit cars in the back rows.
    var specks = new Path2D();
    yard.active.forEach(function (car) {
      var row = rows[car.row];
      if (car.row <= self.near || !car.glow) return;
      if (!row.small) self.place(c, self.sheets[0], LIT, car.x + row.w / 2, row.y, row.w, car.glow);
      else if (car.glow > 0.5) yard.speck(specks, car.x, row.y, Math.max(row.w, 2.2));
    });
    c.globalAlpha = 1; c.fillStyle = yard.look.lit; c.fill(specks);

    for (var r = this.near; r >= 0; r--) {
      var row = rows[r], size = row.w, share = size / rows[0].w, base = row.y + this.leanY.x * share, shift = size / 2 + this.leanX.x * share, middle = base - size * 0.3;
      // Far cars swell more and near cars less, so any of them is easy to see.
      var wide = 46 + size * 1.25, tall = wide * 0.58, most = 0.14 + 22 / size, raised = null;
      for (var i = row.from; i < row.to; i++) {
        var car = yard.cars[i], x = car.x + shift, y = base, width = size;
        if (x + size < 0 || x - size > w) continue;
        if (only && (x + size < only.left || x - size > only.right || base < only.top || base - size * 0.6 > only.bottom)) continue;
        var dx = (x - this.lensX.x) / wide, dy = (middle - this.lensY.x) / tall, near = 1 - dx * dx - dy * dy;
        if (near > 0 && lens > 0) {
          near *= near * lens;
          width *= 1 + most * near;
          x += dx * wide * 0.2 * near;
          y += dy * tall * 0.34 * near;
        }
        var away = Math.hypot((x - lightX) / reach, (middle - lightY) / (reach * 0.72));
        var shine = away < 1 ? Math.min(1, p) * (1 - smooth(0.3, 1, away)) : 0;
        if (this.lifts[i]) (raised = raised || []).push([i, x, y, width, shine, this.lifts[i].x]);
        else this.car(car, row, x, y, width, shine, 0);
      }
      if (raised) raised.sort(function (a, b) { return a[5] - b[5]; }).forEach(function (one) { self.risen(row, one[0], one[1], one[2], one[3], one[4], one[5]); });
    }
    c.restore();
  };

  Live.prototype.car = function (car, row, x, y, width, shine, orange) {
    var c = this.yard.ctx, sheets = this.sheets, tone = car.tone % this.colors.cars.length;
    orange = Math.max(orange, car.glow);
    if (car.glow > 0 && car.glow < 1) width *= 1 + 0.16 * Math.sin(Math.PI * car.glow);   // it hops as it lights
    var s = width <= sheets[0].w ? sheets[0] : width <= sheets[1].w ? sheets[1] : sheets[2];
    if (orange < 1 && shine < 0.98) {
      if (!row.sheet.canvas) this.yard.openSheet(row.sheet);
      if (!row.sheet.done[tone]) this.yard.fillCell(row.sheet, tone);
      this.place(c, row.sheet, tone, x, y, width, 1);
    }
    if (orange < 1 && shine > 0.01) this.place(c, s, tone, x, y, width, shine);
    if (orange > 0) this.place(c, s, LIT, x, y, width, orange);
  };

  // The car you're pointing at, or one on its way back down.
  Live.prototype.risen = function (row, index, x, y, width, shine, up) {
    var c = this.yard.ctx, car = this.yard.cars[index], on = Math.max(0, Math.min(1, up * 1.4 - 0.4));
    var ground = y;
    width *= 1 + 0.1 * up;
    y -= row.w * 0.1 * Math.max(0, up);
    c.globalAlpha = 0.5 * Math.min(1, Math.max(0, up)); c.fillStyle = '#000000';
    c.beginPath(); c.ellipse(x, ground - width * 0.02, width * 0.52, width * 0.045, 0, 0, 7); c.fill();
    this.car(car, row, x, y, width, shine, Math.max(0, Math.min(1, up)));
    if (this.blink && this.blink.car === index) { var t = this.blink.t; on = t < 0.1 ? 1.8 : t < 0.2 ? 0 : t < 0.32 ? 1.8 : t < 0.42 ? 0 : 1; }
    if (on > 0.01) {
      var lampX = x + width * 0.457, lampY = y - width * 0.272;
      c.globalCompositeOperation = 'screen';
      c.globalAlpha = Math.min(1, on * this.colors.beam);
      c.drawImage(this.beam, lampX - width * 0.02, lampY - width * 0.4, width * 1.6, width * 0.8);
      c.globalAlpha = Math.min(1, on * 0.9);
      c.drawImage(this.lamp, lampX - width * 0.22, lampY - width * 0.22, width * 0.44, width * 0.44);
      c.globalCompositeOperation = 'source-over';
    }
    if (index === this.at) this.roof = { x: x - width * 0.12, y: y - width * CAR_H / CAR_W, ground: y };
  };

  /* ---- The sign over a car ----
     put() makes it appear somewhere new, follow() lets it glide, and say()
     changes the words without a jump. `clear` lists things on the page it must
     not cover. When it would, it swings under the car. */
  function Sign(el, yard, clear) {
    this.el = el; this.yard = yard; this.clear = clear || []; this.still = yard.still;
    this.plate = el.querySelector('.plate'); this.row = el.querySelector('.plate i');
    this.text = el.querySelector('.sign-text'); this.title = this.text.querySelector('b'); this.line = this.text.querySelector('span');
    this.pole = el.querySelector('.sign-pole');
    this.x = new Spring(0, 0.34, 0.1); this.y = new Spring(0, 0.34, 0.1);
    this.wide = new Spring(0, 0.34, 0.1); this.on = new Spring(0, 0.32, 0.2);
    this.under = new Spring(0, 0.36);   // 0 above the car, 1 below it
    var self = this, again = function () { self.measure(); };
    if (document.fonts && document.fonts.addEventListener) { document.fonts.addEventListener('loadingdone', again); document.fonts.ready.then(again); }
  }
  Sign.prototype.say = function (words) {
    var key = [words.row, words.title, words.line].join('|');
    if (key === this.key) return;
    this.key = key;
    this.plate.hidden = !words.row;
    this.row.textContent = words.row || '';
    this.title.textContent = words.title;
    this.line.textContent = words.line;
    this.el.classList.toggle('bare', !words.row);
    if (!this.still && this.on.x > 0.05 && this.text.animate) this.text.animate([{ opacity: 0.15 }, { opacity: 1 }], { duration: 170, easing: 'ease-out' });
    this.measure();
  };
  // How much room its words need.
  Sign.prototype.measure = function () {
    if (!this.key) return;
    this.el.classList.remove('wraps');
    this.el.style.width = 'max-content';
    var most = this.yard.w - 24, wide = this.el.offsetWidth + 1;
    if (wide > most) { wide = most; this.el.classList.add('wraps'); this.el.style.width = most + 'px'; }
    this.tall = this.el.offsetHeight;
    this.wide.goal = wide;
    if (this.still || this.on.x < 0.05) this.wide.jump(wide); else run(this);
    this.draw();
  };
  Sign.prototype.put = function (x, y) {
    this.x.jump(x); this.y.jump(y); this.wide.jump(this.wide.goal); this.under.jump(0); this.on.jump(0);
    this.show();
  };
  Sign.prototype.follow = function (x, y, ground) {
    var jump = this.still || this.on.x < 0.05, box = this.yard.el.getBoundingClientRect();
    var left = box.left + this.place(x, this.wide.goal), right = left + this.wide.goal, top = box.top + y - 28 - this.tall;
    var under = this.clear.some(function (el) {
      var other = el.getBoundingClientRect();
      return left < other.right + 12 && right > other.left - 12 && top < other.bottom + 6;
    }) ? 1 : 0;
    this.car = ground - y;
    [[this.x, x], [this.y, y], [this.under, under]].forEach(function (pair) { if (jump) pair[0].jump(pair[1]); else pair[0].goal = pair[1]; });
    run(this);
  };
  // It slides along its pole to stay on the page. The pole stays on the car.
  Sign.prototype.place = function (x, wide) { return Math.max(12, Math.min(x - 34, this.yard.w - wide - 12)); };
  Sign.prototype.show = function () { this.on.goal = 1; run(this); };
  Sign.prototype.hide = function () { this.on.goal = 0; run(this); };
  Sign.prototype.covers = function (event) {
    var box = this.el.getBoundingClientRect();
    return this.on.goal > 0 && event.clientX >= box.left && event.clientX <= box.right && event.clientY >= box.top && event.clientY <= box.bottom + 20;
  };
  Sign.prototype.step = function (dt) {
    var self = this, busy = false;
    [[this.x, 0.1], [this.y, 0.1], [this.wide, 0.1], [this.on, 0.004], [this.under, 0.004]].forEach(function (pair) {
      if (self.still) pair[0].jump(pair[0].goal); else if (pair[0].step(dt, pair[1])) busy = true;
    });
    this.draw();
    return busy;
  };
  Sign.prototype.draw = function () {
    var on = this.on.x, wide = this.wide.x, under = this.under.x, left = this.place(this.x.x, wide), style = this.el.style;
    var pole = Math.max(4, Math.min(wide - 6, this.x.x - left - 1)), below = under > 0.5;
    var top = this.y.x - 28 - this.tall + under * (this.tall + 48 + (this.car || 0));
    style.visibility = on > 0.01 ? 'visible' : 'hidden';
    style.opacity = Math.max(0, Math.min(1, on * 1.5));
    style.width = wide + 'px';
    style.transformOrigin = pole + 'px ' + (below ? '-20px' : 'calc(100% + 26px)');
    style.transform = 'translate3d(' + left + 'px,' + top + 'px,0) scale(' + (0.86 + 0.14 * on) + ')';
    this.pole.style.transform = 'translate(' + pole + 'px,' + (below ? -this.tall - 20 : 0) + 'px) scaleY(' + (below ? 0.77 : 1) + ')';
  };

  window.YWMove = { Spring: Spring, run: run, watch: watch };
  window.YardSign = Sign;
  window.YardLive = function (yard, area, sign) { return yard.live || (yard.live = new Live(yard, area, sign)); };
})();
