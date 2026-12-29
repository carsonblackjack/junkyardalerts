/* Signed-in pages: bright mode, short messages, "are you sure?", settings
   that save themselves, editing a watch, and Explore's live filters. */
(function () {
  'use strict';

  /* ---- Bright mode, for reading a phone in the sun ---- */
  var root = document.documentElement;
  var switches = document.querySelectorAll('[data-theme-switch]'), looks = document.querySelectorAll('[data-theme-pick]');
  function dress() {
    var bright = root.dataset.theme === 'bright';
    switches.forEach(function (button) {
      button.setAttribute('aria-pressed', bright);
      var use = button.querySelector('use');
      if (use) use.setAttribute('href', bright ? '#i-moon' : '#i-sun');
      var name = bright ? 'Dark mode' : 'Bright mode, for reading in the sun';
      if (button.classList.contains('icon-btn')) { button.setAttribute('aria-label', name); button.title = name; button.removeAttribute('aria-pressed'); }
    });
    looks.forEach(function (look) { look.checked = (look.value === 'bright') === bright; });
    document.querySelector('meta[name="theme-color"]').content = bright ? '#F4F1EB' : '#0D0E0E';
    document.querySelectorAll('[data-yard]').forEach(function (el) { if (el.yard) el.yard.dress(bright ? 'paper' : 'dusk'); });
  }
  function setBright(bright) {
    if (bright) root.dataset.theme = 'bright'; else delete root.dataset.theme;
    try { localStorage.setItem('yw-theme', bright ? 'bright' : 'dark'); } catch (error) { /* lasts for this page */ }
    dress();
  }
  switches.forEach(function (button) {
    button.addEventListener('click', function () { setBright(root.dataset.theme !== 'bright'); });
  });
  looks.forEach(function (look) {
    look.addEventListener('change', function () { setBright(look.value === 'bright'); });
  });
  dress();

  /* ---- Short messages at the bottom of the screen ---- */
  var toaster = document.getElementById('toaster'), toastTimer;
  function say(text, button, press) {
    clearTimeout(toastTimer);
    var toast = document.createElement('p');
    toast.className = 'toast';
    toast.append(text);
    if (button) {
      var again = document.createElement('button');
      again.type = 'button';
      again.textContent = button;
      again.addEventListener('click', function () { toaster.textContent = ''; press(); });
      toast.append(again);
    }
    toaster.replaceChildren(toast);
    toastTimer = setTimeout(function () { toaster.textContent = ''; }, button ? 15000 : 4000);
  }

  /* ---- "Are you sure?" before the things you can't take back ----
     On a form or its button: data-ask is the question, data-ask-text what
     will happen, data-ask-yes and data-ask-no the buttons. */
  document.addEventListener('submit', function (event) {
    var form = event.target, button = event.submitter;
    var words = button && button.dataset.ask ? button.dataset : form.dataset;
    if (!words.ask || form.dataset.sure) return;
    event.preventDefault();
    event.stopImmediatePropagation();

    var box = document.createElement('dialog');
    box.className = 'ask';
    box.setAttribute('aria-labelledby', 'ask-title');
    box.innerHTML = '<h2 id="ask-title"></h2><p></p><div><button class="btn" type="button" autofocus></button><button class="btn" type="button"></button></div>';
    box.querySelector('h2').textContent = words.ask;
    box.querySelector('p').textContent = words.askText || '';
    var buttons = box.querySelectorAll('button');
    buttons[0].textContent = words.askNo || 'Cancel';
    buttons[1].textContent = words.askYes || 'Yes';
    buttons[1].classList.add('askBad' in words ? 'bad' : 'main');
    buttons[0].addEventListener('click', function () { box.close(); });
    buttons[1].addEventListener('click', function () {
      box.close();
      form.dataset.sure = '1';
      form.requestSubmit(button);
      delete form.dataset.sure;
    });
    box.addEventListener('click', function (press) { if (press.target === box) box.close(); });
    box.addEventListener('close', function () { box.remove(); });
    document.body.append(box);
    box.showModal();
  }, true);

  /* ---- Copy and share buttons ---- */
  document.querySelectorAll('[data-copy]').forEach(function (button) {
    var label = button.querySelector('span'), name = label.textContent, timer;
    button.addEventListener('click', function () {
      navigator.clipboard.writeText(button.dataset.copy).then(function () {
        label.textContent = 'Copied';
        clearTimeout(timer);
        timer = setTimeout(function () { label.textContent = name; }, 1800);
      }).catch(function () { say('Your browser blocked the copy. Press and hold the text to copy it.'); });
    });
  });
  if (navigator.share && matchMedia('(pointer: coarse)').matches) {
    document.querySelectorAll('[data-share]').forEach(function (button) {
      button.hidden = false;
      button.addEventListener('click', function () {
        navigator.share({ text: button.dataset.share }).catch(function () { /* they closed it */ });
      });
    });
  }

  /* ---- Long tables: the first few rows, the rest a press away, and a box
     to find one ---- */
  document.querySelectorAll('table[data-long]').forEach(function (table) {
    var rows = [].slice.call(table.tBodies[0].rows), few = +table.dataset.long, all = rows.length <= few + 2;
    var box = document.querySelector('[data-find-in="' + table.id + '"]');
    var none = document.createElement('p'), more = document.createElement('button');
    none.className = 'none-found';
    none.setAttribute('role', 'status');
    more.className = 'btn small table-more';
    more.type = 'button';
    more.textContent = 'Show all ' + rows.length.toLocaleString('en-US') + ' ' + table.dataset.noun;
    more.addEventListener('click', function () { all = true; show(); rows[few].cells[0].tabIndex = -1; rows[few].cells[0].focus(); });
    table.after(none, more);
    function show() {
      var words = box ? box.value.trim().toLowerCase() : '', found = 0;
      rows.forEach(function (row, i) {
        var match = !words || row.textContent.toLowerCase().indexOf(words) >= 0;
        found += match;
        row.hidden = !match || (!words && !all && i >= few);
      });
      more.hidden = all || !!words;
      none.hidden = found > 0;
      none.textContent = found ? '' : 'Nothing matches “' + box.value.trim() + '”.';
    }
    if (box) box.addEventListener('input', show);
    show();
  });

  /* ---- Settings save as you change them ---- */
  var prefs = document.querySelector('form[data-autosave]');
  if (prefs) {
    var every = prefs.querySelector('[data-every-yard]'), picks = [].slice.call(prefs.querySelectorAll('[name="preferred_yards"]'));
    var tellYards = function () {
      var names = picks.filter(function (pick) { return pick.checked; }).map(function (pick) { return pick.dataset.short; });
      var last = names.length > 1 ? (names.length > 2 ? ',' : '') + ' and ' + names.pop() : '';
      document.getElementById('yards-note').textContent = names.length
        ? 'You’ll only hear about ' + names.join(', ') + last + '.'
        : 'You’ll hear about all ' + picks.length + ' yards.';
    };
    // Picking none means every yard, and so does picking them all.
    var tidyYards = function (changed) {
      var on = picks.filter(function (pick) { return pick.checked; }).length;
      var all = changed === every || !on || on === picks.length;
      every.checked = all;
      if (all) picks.forEach(function (pick) { pick.checked = false; });
      tellYards();
    };
    var saving = false, again = false;
    var save = function () {
      if (saving) { again = true; return; }
      saving = true;
      fetch(prefs.action, {
        method: 'POST', keepalive: true, headers: { Accept: 'application/json' }, body: new URLSearchParams(new FormData(prefs))
      }).then(function (response) {
        if (response.redirected) { location.href = response.url; return; }   // logged out
        if (!response.ok) throw new Error('not saved');
        saving = false;
        if (again) { again = false; save(); } else say('Saved');
      }).catch(function () {
        saving = again = false;
        say('That didn’t save.', 'Try again', save);
      });
    };
    prefs.addEventListener('change', function (event) {
      if (event.target === every || picks.indexOf(event.target) >= 0) tidyYards(event.target);
      save();
    });
    prefs.addEventListener('submit', function (event) { event.preventDefault(); save(); });
    tellYards();
  }

  /* ---- Editing a watch, right where it is ---- */
  function setEditing(id, open) {
    var form = document.getElementById('edit-' + id), link = document.querySelector('[data-edit-watch="' + id + '"]');
    form.classList.toggle('open', open);
    link.setAttribute('aria-expanded', open);
    if (!open) { link.focus(); return; }
    var model = form.elements.model;
    if (!form.dataset.filled) {
      form.dataset.filled = '1';
      window.YW.countsFor(form.dataset.make).then(function (models) {
        Object.keys(models || {}).sort().forEach(function (name) {
          if (name !== model.value) model.add(new Option(window.YW.modelName(name), name));
        });
      });
    }
    model.focus();
  }
  document.querySelectorAll('[data-edit-watch]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      event.preventDefault();
      setEditing(link.dataset.editWatch, link.getAttribute('aria-expanded') !== 'true');
    });
  });
  document.querySelectorAll('[data-edit-cancel]').forEach(function (link) {
    link.addEventListener('click', function (event) {
      event.preventDefault();
      setEditing(link.dataset.editCancel, false);
    });
  });
  // These links act like buttons, so the space bar should press them too.
  document.addEventListener('keydown', function (event) {
    if (event.key === ' ' && event.target.matches && event.target.matches('a[role="button"]')) { event.preventDefault(); event.target.click(); }
  });

  /* ---- Explore: changing a filter swaps in the new results ---- */
  var filters = document.getElementById('filters'), results = document.getElementById('results');
  if (filters && results) {
    var latest = 0, address = function () { return location.pathname + location.search; }, shown = address();
    var show = function () {
      var query = new URLSearchParams();
      new FormData(filters).forEach(function (value, name) {
        if (value && !(name === 'sort' && value === 'newest')) query.set(name, value);
      });
      var url = filters.getAttribute('action') + (query.toString() ? '?' + query : ''), mine = ++latest;
      results.setAttribute('aria-busy', 'true');
      fetch(url, { headers: { Accept: 'text/html' } }).then(function (response) {
        if (!response.ok || response.redirected) throw new Error('not the page we asked for');
        return response.text();
      }).then(function (html) {
        if (mine !== latest) return;   // a newer change is on its way
        var fresh = new DOMParser().parseFromString(html, 'text/html');
        document.querySelectorAll('[data-swap]').forEach(function (part) {
          part.innerHTML = fresh.getElementById(part.id).innerHTML;
        });
        results.removeAttribute('aria-busy');
        history.pushState(null, '', url);
        shown = address();
      }).catch(function () { if (mine === latest) location.href = url; });
    };
    // The sort menu sits beside the results but belongs to this form.
    document.addEventListener('change', function (event) { if (event.target.form === filters) show(); });
    filters.addEventListener('submit', function (event) { event.preventDefault(); show(); });
    // Back and Forward. "Skip to content" lands here too, and must not reload.
    window.addEventListener('popstate', function () { if (address() !== shown) location.reload(); });
    var picked = filters.querySelector('.yard-chips input:checked');
    if (picked && picked.value) picked.parentNode.scrollIntoView({ block: 'nearest', inline: 'center' });

    // Check off a car you've seen in person. Yards have bad signal, so if it
    // doesn't save, say so and put the box back.
    results.addEventListener('change', function (event) {
      var box = event.target;
      if (!box.dataset.spotted) return;
      var row = box.closest('.find');
      var problem = 'That didn’t save. Check your signal and try again.';
      box.disabled = true;
      fetch('/spotted/toggle/' + box.dataset.spotted, { method: 'POST' }).then(function (response) {
        if (response.status === 404) problem = 'That car has left the yard.';
        if (!response.ok || response.redirected) throw new Error('not saved');
        return response.json();
      }).then(function (saved) {
        box.checked = saved.spotted;
      }).catch(function () {
        box.checked = !box.checked;
        say(problem);
      }).then(function () {
        box.disabled = false;
        row.classList.toggle('seen', box.checked);
      });
    });
  }
})();
