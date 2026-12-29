/* Small things every page needs. Every page works without this file. */
(function () {
  'use strict';

  // Show or hide what's typed in a password box.
  document.querySelectorAll('[data-reveal]').forEach(function (button) {
    var input = document.getElementById(button.dataset.reveal);
    button.addEventListener('click', function () {
      var show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.textContent = show ? 'Hide' : 'Show';
      button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
      input.focus();
    });
  });

  // An email typed on the home page carries over to the sign-up form.
  var email = document.querySelector('.panel input[type="email"]');
  try {
    var typed = sessionStorage.getItem('yw-email');
    if (typed && email && !email.value) { email.value = typed; sessionStorage.removeItem('yw-email'); }
  } catch (error) { /* storage is off, so they type it again */ }

  // On phones, some forms fold away behind a button that names them.
  document.querySelectorAll('[data-toggle]').forEach(function (button) {
    var target = document.getElementById(button.dataset.toggle);
    button.addEventListener('click', function () {
      var open = target.classList.toggle('open');
      button.setAttribute('aria-expanded', open);
      if (open) target.querySelector('select, input').focus();
    });
  });

  // One click, one submit: a second tap on a slow connection does nothing.
  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (event.defaultPrevented || form.method !== 'post') return;
    if (form.dataset.sent) { event.preventDefault(); return; }
    form.dataset.sent = '1';
    var button = event.submitter;
    if (button && button.classList.contains('btn')) {
      button.setAttribute('aria-busy', 'true');
      if (button.dataset.busy) { button.dataset.idle = button.textContent; button.textContent = button.dataset.busy; }
    }
  });
  // Coming back with the Back button shows a fresh form.
  window.addEventListener('pageshow', function (event) {
    if (!event.persisted) return;
    document.querySelectorAll('form[data-sent]').forEach(function (form) { delete form.dataset.sent; });
    document.querySelectorAll('.btn[aria-busy="true"]').forEach(function (button) {
      button.removeAttribute('aria-busy');
      if (button.dataset.idle) button.textContent = button.dataset.idle;
    });
  });

  /* Car pickers. In any form marked data-car-picker, choosing a make fills
     in its models, and changing anything updates the count of matching cars
     in the yards: data-tally names the line that shows it, and data-picture
     the yard picture that lights that many cars. Other scripts can listen
     for "car:count" on the form. */
  var counts = {};
  function countsFor(make) {
    if (!make) return Promise.resolve({});
    if (!counts[make]) {
      counts[make] = fetch('/api/counts/' + encodeURIComponent(make))
        .then(function (response) { return response.ok ? response.json() : {}; })
        .catch(function () { delete counts[make]; return null; });
    }
    return counts[make];
  }

  // The same rules as display_model in web/outreach.py, for names in menus.
  var ODD = {
    '4RUNNER': '4Runner', LESABRE: 'LeSabre', DEVILLE: 'DeVille', TRAILBLAZER: 'TrailBlazer', 'S-TYPE': 'S-Type',
    'X-TYPE': 'X-Type', 'E-CLASS': 'E-Class', 'C-CLASS': 'C-Class', 'S-CLASS': 'S-Class', I30: 'i30', I35: 'i35',
    XA: 'xA', XB: 'xB', XD: 'xD', TC: 'tC', IM: 'iM', IQ: 'iQ'
  };
  var SHORT = ' AM AIR BIG CAB CAR DEL EOS EXT FE FIT FOX ION KA MAX NEW RAM RED RIO SKY SOL VAN VUE ';
  function modelName(model) {
    return model.trim().split(/\s+/).map(function (word) {
      var upper = word.toUpperCase();
      if (ODD[upper]) return ODD[upper];
      if (/^\d{3}[IDX]+$/.test(upper)) return upper.toLowerCase();
      if (/^[A-Z]+$/.test(upper) && (upper.length > 3 || SHORT.indexOf(' ' + upper + ' ') >= 0)) {
        return upper[0] + upper.slice(1).toLowerCase();
      }
      return upper;
    }).join(' ');
  }

  function carPicker(form) {
    var make = form.elements.make, model = form.elements.model;
    var from = form.elements.year_from, to = form.elements.year_to;

    function fillModels(models) {
      var keep = model.value;
      while (model.options.length > 1) model.remove(1);
      Object.keys(models).sort().forEach(function (name) {
        model.add(new Option(modelName(name), name, false, name === keep));
      });
      model.disabled = !make.value;
    }

    function update() {
      var picked = make.value;
      return countsFor(picked).then(function (models) {
        if (make.value !== picked) return;   // they've moved on
        if (!models) { form.dispatchEvent(new CustomEvent('car:count', { detail: { total: null } })); return; }
        var low = from.value || '0000', high = to.value || '9999';
        if (low > high && from.value && to.value) { var swap = low; low = high; high = swap; }
        var total = 0, shapes = {};   // {pickup: 49}, for the yard picture
        Object.keys(models).forEach(function (name) {
          if (model.value && model.value !== name) return;
          var shape = models[name].shape, years = models[name].years;
          Object.keys(years).forEach(function (year) {
            if (year < low || year > high) return;
            total += years[year];
            shapes[shape] = (shapes[shape] || 0) + years[year];
          });
        });
        form.dispatchEvent(new CustomEvent('car:count', {
          detail: {
            total: picked ? total : null, shapes: shapes, make: picked ? make.options[make.selectedIndex].text : '',
            model: model.value ? model.options[model.selectedIndex].text : '',
            low: from.value && low !== '0000' ? low : '', high: to.value && high !== '9999' ? high : '',
            key: [picked, model.value, low, high].join('|')
          }
        }));
      });
    }

    form.addEventListener('car:count', function (event) { show(form, event.detail); });

    if (make.tagName === 'SELECT') {
      make.addEventListener('change', function () {
        var picked = make.value;
        model.value = '';
        countsFor(picked).then(function (models) { if (make.value === picked) fillModels(models || {}); });
        update();
      });
      if (make.value) countsFor(make.value).then(function (models) { fillModels(models || {}); update(); });
      else model.disabled = true;
    }
    [model, from, to].forEach(function (field) { field.addEventListener('change', update); });
    form.yardCount = update;
    // Set the make and model in one go, for scripts that know the car.
    form.pickCar = function (car) {
      make.value = car.make;
      from.value = to.value = '';
      return countsFor(car.make).then(function (models) {
        if (make.value !== car.make) return;
        fillModels(models || {});
        model.value = car.model;
        return update();
      });
    };
  }

  // "49 Subaru Outbacks (2003–2007) in the yards right now."
  function show(form, car) {
    var tally = document.getElementById(form.dataset.tally || ''), picture = document.getElementById(form.dataset.picture || '');
    if (picture && picture.yard && car.total !== null) picture.yard.light(car.shapes, car.key);
    if (!tally) return;
    if (!tally.dataset.opening) tally.dataset.opening = tally.innerHTML;
    tally.classList.toggle('found', car.total > 0);
    if (car.total === null) { tally.innerHTML = tally.dataset.opening; return; }

    var years = '';
    if (car.low && car.high) years = ' (' + (car.low === car.high ? car.low : car.low + '–' + car.high) + ')';
    else if (car.low) years = ' (' + car.low + ' and newer)';
    else if (car.high) years = ' (' + car.high + ' and older)';
    var one = (car.model ? car.make + ' ' + car.model : car.make + ' vehicle').replace(/-/g, '-\u2060');   // keeps F-150 on one line
    var many = one + (/(s|x|z|ch|sh)$/i.test(one) ? 'es' : 's');
    tally.textContent = '';
    if (car.total) {
      var number = document.createElement('b');
      number.textContent = car.total.toLocaleString('en-US');
      tally.append(number, ' ' + (car.total === 1 ? one : many) + years + ' in the yards right now.' + (form.dataset.tail || ''));
    } else {
      tally.append('No ' + many + years + ' right now. Watch for one and we’ll email you when it shows up.');
    }
  }
  document.querySelectorAll('form[data-car-picker]').forEach(carPicker);
  window.YW = { modelName: modelName, carPicker: carPicker, countsFor: countsFor };

  /* Section links beside the legal pages, built from their headings. */
  document.querySelectorAll('[data-doc-nav]').forEach(function (nav) {
    var links = [];
    document.querySelectorAll('.doc article h2').forEach(function (heading, i) {
      heading.id = heading.id || 'section-' + (i + 1);
      var link = document.createElement('a');
      link.href = '#' + heading.id;
      link.textContent = heading.textContent;
      nav.appendChild(link);
      links.push([heading, link]);
    });
    function here() {
      var current = links[0];
      links.forEach(function (pair) { if (pair[0].getBoundingClientRect().top < 160) current = pair; });
      if (window.innerHeight + window.scrollY > document.documentElement.scrollHeight - 40) current = links[links.length - 1];
      links.forEach(function (pair) { pair[1].classList.toggle('here', pair === current); });
    }
    if (links.length) { here(); window.addEventListener('scroll', here, { passive: true }); }
  });
})();
