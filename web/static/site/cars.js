/* The cars in the yard picture, one drawing for each kind. They face right,
   with their wheels on the ground at y = 158.5. "crossover" is the logo's car,
   which is 316.6 wide. The kinds are picked in car_shapes.py. */
(function () {
  'use strict';
  var GROUND = 158.5;

  /* outline  from the back bumper over the roof to the front bumper; the
              floor and the wheel wells are added by build()
     glass    each window, corner by corner
     wheels   the middle of each one, and r is their size
     lines    doors and panels        crease   the light along its side
     lamp     the headlight           tail     the tail light
     roof     where a sign's pole stands */
  var KINDS = {
    sedan: {
      wide: 324, wheels: [70, 256], floor: 123.5,
      outline: 'M9 123.5C4 121 1.5 115 1.5 106L2 82C2.5 70 5 62 13 58.5C27 54 46 53 62 52C78 40 93 28 110 24.5C126 21.5 158 21 174 23C193 25.5 214 41 233 55.5C263 57 291 61 307 68.5C318 74 322.5 84 322.5 97L322.5 108C322.5 117 318 122.5 310 123.5',
      glass: [[83, 53, 107, 33, 137, 31.5, 137, 53], [148, 31.5, 173, 32.5, 202, 53, 148, 53]],
      lines: 'M142.5 55V119M208 57Q206 86 194 103M99 55Q104 80 113 100', crease: 'M8 72Q150 63 296 73',
      handles: 'M118 68H132M184 68H198', lamp: [309, 79, 9, 4.5, 0.5], tail: [6, 73, 3.5, 7], roof: [142, 22]
    },
    fullsize: {
      wide: 344, wheels: [76, 272], floor: 123.5,
      outline: 'M8 123.5C4 122 2 118 2 111L2 66C2 60 4 57.5 10 57L82 54C90 43 99 31 108 26C113 23.5 118 23 126 22.5L186 22.5C194 22.5 199 24 205 28.5C216 37 227 47 236 56L318 60.5C333 61.5 341 64 342 72L342.5 110C342.5 118 340 122.5 334 123.5',
      glass: [[96, 53, 115, 32.5, 151, 31.5, 151, 53], [161, 31.5, 189, 31.5, 214, 53, 161, 53]],
      lines: 'M156 55V119M221 57Q220 88 210 106M106 55Q108 82 118 104', crease: 'M4 76H340',
      handles: 'M130 66H146M194 66H210', lamp: [336, 73, 5, 6, 0], tail: [6, 68, 3.5, 7], roof: [156, 22]
    },
    coupe: {
      wide: 316, wheels: [66, 250], floor: 123.5,
      outline: 'M9 123.5C4 121 1.5 115 1.5 106L2 86C2.5 74 5 66 13 63.5C24 60.5 34 60 44 59.5C64 47 90 36 116 33C134 31 148 31.5 160 34.5C178 39.5 195 51 211 62.5C247 63.5 281 67.5 299 74.5C310 79 314.5 88 314.5 100L314.5 109C314.5 117.5 311 122.5 303 123.5',
      glass: [[68, 60, 104, 43, 112, 42, 112, 60], [121, 41.5, 154, 42.5, 183, 60, 121, 60]],
      lines: 'M116 62Q114 90 118 119M194 64Q194 88 186 104', crease: 'M8 78Q150 68 290 79',
      handles: 'M123 74H138', lamp: [300, 84, 9, 4, 0.5], tail: [6, 77, 3.5, 6], roof: [136, 32]
    },
    hatch: {
      wide: 272, wheels: [54, 214], floor: 123.5,
      outline: 'M10 123.5C4 121 1.5 115 1.5 106L2 76C3 63 9 53 15 44C23 32 31 21 44 17.5C58 14.5 110 13.5 132 15.5C151 18 169 32 190 50C216 53 243 57.5 256 65.5C267 72.5 270.5 84 270.5 97L270.5 108C270.5 117.5 267 122.5 259 123.5',
      glass: [[25, 49, 43, 27, 86, 26, 86, 49], [97, 26, 131, 27, 160, 49, 97, 49]],
      lines: 'M91.5 52V114M168 53Q168 84 157 104', crease: 'M8 68Q130 61 250 70',
      handles: 'M68 66H82M143 66H157', lamp: [258, 77, 8.5, 5, 0.6], tail: [7, 66, 3.5, 9], roof: [92, 15]
    },
    wagon: {
      wide: 326, wheels: [72, 258], floor: 123.5,
      outline: 'M9 123.5C4 121 1.5 115 1.5 106L2 78C3 65 7 56 12 47C18 36 24 28 37 24.5C60 20.5 150 19.5 175 21.5C196 24 215 39.5 235 55C265 57 293 61 309 68.5C320 74 324.5 84 324.5 97L324.5 108C324.5 117 320 122.5 312 123.5',
      glass: [[22, 52, 37, 33, 72, 31.5, 72, 52], [82, 31, 130, 30.5, 130, 52, 82, 52], [141, 30.5, 174, 31.5, 203, 52, 141, 52]],
      lines: 'M135.5 54V119M210 56Q208 86 196 103M77 54Q84 80 107 102', crease: 'M8 70Q150 62 298 72',
      handles: 'M112 67H126M184 67H198', lamp: [311, 79, 9, 4.5, 0.5], tail: [7, 66, 3.5, 9], roof: [120, 20],
      rack: 'M52 21L56 14H164L170 20'
    },
    crossover: {
      wide: 316.6, wheels: [64.2, 253.6], floor: 123.5,
      outline: 'M13 122C5 119 1 114 0.7 107L0.7 68C1 58 4 52 8 46C15 35 27 21 38 11C45 4 53 0.500 64 0.200L186 0.200C196 0.400 204 5 213 13C224 23 231 31 240 40C245 44.500 248 46.500 254 47.800C266 50 280 52 292 54.500C305 57.500 316 68 316 86L316 108C315 116 310 121 301 123.5',
      glass: [[29, 47, 60, 15.500, 120.500, 15.500, 120.500, 47], [134.500, 15.500, 184, 15.500, 216, 47, 134.500, 47]],
      lines: 'M127.500 50V119M222 52Q219 84 207 104', crease: 'M7 66Q150 60 292 69',
      handles: 'M104 64H118M196 64H210', lamp: [303, 72, 9.5, 5, 0.72], tail: [4.6, 72, 3, 9], roof: [122, 0]
    },
    suv: {
      wide: 324, wheels: [68, 258], r: 31, floor: 119,
      outline: 'M9 119C4 117 1.5 112 1.5 104L2 54C3 34 8 14 15 4C19 -2 27 -4.5 39 -5L170 -5C186 -4.5 194 1 203 12L232 45.5C264 46.5 293 49 308 54.5C318.5 59 322.5 67 322.5 79L322.5 104C322.5 112.5 318.5 118 310 119',
      glass: [[17, 42, 26, 8, 64, 7, 64, 42], [75, 7, 126, 7, 126, 42, 75, 42], [137, 7, 171, 7, 182, 11, 209, 42, 137, 42]],
      lines: 'M131.5 45V114M215 46Q215 80 202 100M70 45Q74 74 102 96', crease: 'M7 62Q150 57 306 61',
      handles: 'M107 59H122M190 59H205', lamp: [313, 66, 6, 7, 0], tail: [6, 56, 3.5, 11], roof: [128, -5],
      rack: 'M44 -4L48 -11H168L174 -4'
    },
    pickup: {
      wide: 344, wheels: [70, 278], r: 31, floor: 119,
      outline: 'M9 119C4 118 2 114 2 107L2 55C2 50.5 4 49 8 49L130 49C130.5 34 132 18 135 9C138 1 144 -2 154 -3C172 -4.5 194 -4.5 207 -1.5C221 2.5 233 24 247 46C282 47 313 49 328 55C338.5 60 342.5 68 342.5 80L342.5 104C342.5 112.5 338.5 118 330 119',
      glass: [[142, 42, 145, 10.5, 168, 9, 168, 42], [179, 9, 203, 10, 224, 42, 179, 42]],
      lines: 'M130.5 50V115M173.5 44V115M233 48Q232 80 222 100M3 59H130', crease: 'M8 70Q160 66 326 66',
      handles: 'M184 58H199', lamp: [333, 67, 6, 7, 0], tail: [5.5, 66, 3, 10], roof: [180, -4]
    },
    minivan: {
      wide: 324, wheels: [64, 258], floor: 123.5,
      outline: 'M9 123.5C4 121 1.5 115 1.5 106L2 64C3 44 8 24 15 12C20 4 28 0.5 42 0C80 -1.5 138 -1.5 158 0.5C184 4 210 27 238 50C264 54 291 61 306 71C317 79 322.5 89 322.5 101L322.5 109C322.5 117.5 318 122.5 310 123.5',
      glass: [[16, 48, 26, 13, 76, 11.5, 76, 48], [87, 11.5, 142, 11.5, 142, 48, 87, 48], [153, 12, 163, 13, 206, 48, 153, 48]],
      lines: 'M147.5 51V119M81.5 51V93M212 52Q212 84 200 104M10 62H81', crease: 'M147 66Q230 66 292 74',
      handles: 'M126 66H140M154 66H168', lamp: [306, 82, 10, 5.5, 0.65], tail: [6, 50, 3.5, 12], roof: [112, -1]
    },
    van: {
      wide: 328, wheels: [72, 264], r: 30, floor: 121,
      outline: 'M9 121C4 119 1.5 114 1.5 106L2 -4C2.5 -16 8 -21 19 -21.5L212 -22C227 -21.5 236 -14 244 0L268 45C290 47 309 52 317 61C324 68 326.5 77 326.5 89L326.5 106C326.5 115 322.5 120 314 121',
      glass: [[192, 40, 192, -8, 220, -8, 230, -2, 252, 40]],
      lines: 'M182 -16V116M258 46Q258 72 250 89M104 -16V102M182 58H8', crease: 'M8 72Q160 70 308 74',
      handles: 'M170 46V60M196 56H210', lamp: [317, 74, 7, 7, 0.3], tail: [5.5, 56, 3, 13], roof: [140, -22]
    },
    jeep: {
      wide: 300, wheels: [80, 236], r: 33, floor: 113, spare: [20, 68, 19],
      outline: 'M30 113C27 113 26 111 26 108L27 60C27 55 29 50 30 46L36 12C37 5 41 2 48 2L156 2C160 2 162 4 163 8L173 50C206 50 248 52 274 55C280 56 282 59 282 64L282 93H295C298 93 299 95 299 98V104C299 107 297 108 294 108H285L283 113',
      glass: [[44, 47, 49, 13, 97, 12, 97, 47], [107, 12, 152, 12, 161, 47, 107, 47]],
      lines: 'M102 50V88M170 52V106', crease: 'M30 62H276', handles: 'M109 62H123',
      lamp: [278, 70, 4, 8, 0], tail: [29, 76, 3, 7], roof: [100, 2]
    },
    beetle: {
      wide: 268, wheels: [54, 212], floor: 123.5,
      outline: 'M8 120C4 116 3 110 4 104C5 90 14 78 32 70C38 40 70 9 112 8C150 8 172 32 188 60C214 62 238 70 250 82C262 92 267 106 264 116C263 121 259 123.5 254 123.5',
      glass: [[51, 54, 66, 32, 100, 21, 100, 54], [111, 20, 132, 24, 158, 54, 111, 54]],
      lines: 'M105.500 57Q100 90 108 118M172 60Q174 90 164 108', crease: 'M36 72Q120 64 186 66',
      handles: 'M112 70H126', lamp: [247, 92, 7, 9, 0.35], tail: [9, 92, 5, 7], roof: [106, 8]
    }
  };

  function panes(list) {
    var path = new Path2D();
    list.forEach(function (p) {
      var n = p.length / 2;
      path.moveTo((p[0] + p[2]) / 2, (p[1] + p[3]) / 2);
      for (var i = 1; i <= n; i++) path.arcTo(p[i % n * 2], p[i % n * 2 + 1], p[(i + 1) % n * 2], p[(i + 1) % n * 2 + 1], 3.5);
      path.closePath();
    });
    return path;
  }

  function build(kind) {
    var car = KINDS[kind], r = car.r = car.r || 29, middle = GROUND - r, well = r + 8.5, d = car.outline;
    var half = Math.sqrt(well * well - Math.pow(middle - car.floor, 2));
    car.wheels.slice().reverse().forEach(function (x) { d += 'L' + (x + half) + ' ' + car.floor + 'A' + well + ' ' + well + ' 0 0 0 ' + (x - half) + ' ' + car.floor; });
    car.body = new Path2D(d + 'Z');
    if (car.rack) car.rack = new Path2D(car.rack);
    if (car.spare) { d = car.spare; car.spare = new Path2D(); car.spare.arc(d[0], d[1], d[2], 0, 7); }
    car.panes = panes(car.glass);
    ['lines', 'crease', 'handles'].forEach(function (part) { car[part] = new Path2D(car[part]); });
    car.tires = new Path2D();
    car.wheels.forEach(function (x) { car.tires.moveTo(x + r, middle); car.tires.arc(x, middle, r, 0, 7); });
    return car;
  }

  window.YardCars = {};
  Object.keys(KINDS).forEach(function (kind) { window.YardCars[kind] = build(kind); });
})();
