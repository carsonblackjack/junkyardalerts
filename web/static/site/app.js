/* Signed-in pages: bright mode, short messages, "are you sure?", settings
   that save themselves, editing a watch, checking off cars, the feedback
   form, and Explore's live filters. */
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

  /* ---- A box marked data-working looks again every few seconds, until
     what it's waiting for is done ---- */
  (function lookAgain() {
    var box = document.querySelector('[data-working]');
    if (box) setTimeout(function () {
      fetch(location.pathname).then(function (response) { return response.text(); }).then(function (page) {
        var now = new DOMParser().parseFromString(page, 'text/html').getElementById(box.id);
        if (!now) return;
        box.replaceChildren.apply(box, now.childNodes);   // the box itself stays, so the page doesn't jump
        box.toggleAttribute('data-working', now.hasAttribute('data-working'));
        lookAgain();
      }).catch(lookAgain);
    }, 3000);
  })();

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

  /* ---- Checking off the cars you've seen ----
     Yards have bad signal. So a check shows right away, stays on the phone,
     and keeps being sent until it's saved. walk.js listens for "yw:check"
     and "yw:unsent". */
  var list = document.querySelector('[data-checks]'), catchUp = null;
  if (list) {
    var place = 'yw-checks-' + list.dataset.checks, checks = {}, sending = false, tries = 0, again;
    try { checks = JSON.parse(localStorage.getItem(place)) || {}; } catch (error) { /* none kept */ }
    var keep = function () { try { localStorage.setItem(place, JSON.stringify(checks)); } catch (error) { /* lasts for this page */ } };
    var unsent = function () { return Object.keys(checks).filter(function (id) { return !checks[id].saved; }); };
    var tell = function (name, detail) { document.dispatchEvent(new CustomEvent(name, { detail: detail })); };

    var send = function () {
      var id = unsent()[0];
      clearTimeout(again);
      if (sending || !id) return;
      var on = checks[id].on;
      sending = true;
      fetch('/spotted/' + id, { method: 'POST', keepalive: true, body: new URLSearchParams({ on: on ? '1' : '' }) }).then(function (response) {
        if (response.redirected) throw new Error('logged out');
        if (!response.ok && response.status !== 404) throw new Error('not saved');
        return response.json();
      }).then(function (answer) {
        if (answer.gone) { delete checks[id]; say('That car has left the yard.'); }
        else if (checks[id].on === on) checks[id].saved = answer.at;
        keep();
        sending = false;
        tries = 0;
        if (unsent().length) send(); else tell('yw:unsent', '');
      }).catch(function (error) {
        sending = false;
        var out = error.message === 'logged out';
        if (!tries++ && !list.matches('.walk-list')) say(out ? 'You’re logged out, so that didn’t save.' : 'No signal. We’ll save that when it’s back.');
        tell('yw:unsent', out ? 'logged out' : 'no signal');
        if (!out) again = setTimeout(send, Math.min(60, 5 * tries) * 1000);
      });
    };

    /* What a page shows can be older than what this phone knows: it was made
       before the last few checks were saved, or they haven't been yet. */
    catchUp = function (made) {
      Object.keys(checks).forEach(function (id) {
        if (checks[id].saved && checks[id].saved <= made) { delete checks[id]; return; }
        var box = list.querySelector('[data-spotted="' + id + '"]');
        if (box) box.checked = checks[id].on;
      });
      keep();
    };
    catchUp(+list.dataset.made);
    send();
    list.addEventListener('change', function (event) {
      var box = event.target;
      if (!box.dataset.spotted) return;
      checks[box.dataset.spotted] = { on: box.checked };
      keep();
      tell('yw:check', box);
      send();
    });
    window.addEventListener('online', send);
    document.addEventListener('visibilitychange', function () { if (!document.hidden) send(); });
  }
  // The walk lists kept on this phone are gone once you log out.
  document.addEventListener('click', function (event) {
    if (window.caches && event.target.closest && event.target.closest('a[href="/logout"]')) caches.delete('walk');
  });

  /* ---- Feedback: what you've written stays on this device until it's sent ---- */
  var letter = document.getElementById('feedback');
  if (letter) {
    var draft = 'yw-feedback-' + letter.dataset.draft;
    var keepDraft = function () {
      var words = {};
      new FormData(letter).forEach(function (value, name) { if (value) words[name] = value; });
      try { localStorage.setItem(draft, JSON.stringify(words)); } catch (error) { /* lasts for this page */ }
    };
    try {
      if (letter.matches('form')) {
        var words = JSON.parse(localStorage.getItem(draft)) || {};
        Object.keys(words).forEach(function (name) { if (letter.elements[name]) letter.elements[name].value = words[name]; });
      } else localStorage.removeItem(draft);
    } catch (error) { /* nothing kept */ }
    letter.addEventListener('input', keepDraft);

    // A second tap on a number takes it back.
    letter.querySelectorAll('.score').forEach(function (score) {
      var picked = score.querySelector('input:checked');
      score.addEventListener('click', function (event) {
        if (!event.target.matches('input')) return;
        if (event.target === picked) { picked.checked = false; picked = null; keepDraft(); }
        else picked = event.target;
      });
    });
  }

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
        catchUp(+fresh.getElementById('results').dataset.made);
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
  }
})();
