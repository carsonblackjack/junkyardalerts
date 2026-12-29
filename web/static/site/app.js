/* Signed-in pages: bright mode, editing a watch, and Explore's live filters. */
(function () {
  'use strict';

  /* ---- Bright mode, for reading a phone in the sun ---- */
  var root = document.documentElement;
  var switches = document.querySelectorAll('[data-theme-switch]');
  function dress() {
    var bright = root.dataset.theme === 'bright';
    switches.forEach(function (button) {
      button.setAttribute('aria-pressed', bright);
      var use = button.querySelector('use');
      if (use) use.setAttribute('href', bright ? '#i-moon' : '#i-sun');
      var name = bright ? 'Dark mode' : 'Bright mode, for reading in the sun';
      if (button.classList.contains('icon-btn')) { button.setAttribute('aria-label', name); button.title = name; button.removeAttribute('aria-pressed'); }
    });
    document.querySelector('meta[name="theme-color"]').content = bright ? '#F4F1EB' : '#0D0E0E';
    document.querySelectorAll('[data-yard]').forEach(function (el) { if (el.yard) el.yard.dress(bright ? 'paper' : 'dusk'); });
  }
  switches.forEach(function (button) {
    button.addEventListener('click', function () {
      var bright = root.dataset.theme !== 'bright';
      if (bright) root.dataset.theme = 'bright'; else delete root.dataset.theme;
      try { localStorage.setItem('yw-theme', bright ? 'bright' : 'dark'); } catch (error) { /* lasts for this page */ }
      dress();
    });
  });
  dress();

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

  /* ---- Short messages at the bottom of the screen ---- */
  var toast = document.getElementById('toast'), toastTimer;
  function say(text) {
    if (!toast) return;
    toast.textContent = text;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { toast.hidden = true; }, 5000);
  }

  /* ---- Explore: changing a filter swaps in the new results ---- */
  var filters = document.getElementById('filters'), results = document.getElementById('results');
  if (filters && results) {
    var latest = 0;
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
      }).catch(function () { if (mine === latest) location.href = url; });
    };
    // The sort menu sits beside the results but belongs to this form.
    document.addEventListener('change', function (event) { if (event.target.form === filters) show(); });
    filters.addEventListener('submit', function (event) { event.preventDefault(); show(); });
    window.addEventListener('popstate', function () { location.reload(); });
    var picked = filters.querySelector('.yard-chips input:checked');
    if (picked && picked.value) picked.parentNode.scrollIntoView({ block: 'nearest', inline: 'center' });

    // Check off a car you've seen in person. Yards have bad signal, so if it
    // doesn't save, say so and put the box back.
    results.addEventListener('change', function (event) {
      var box = event.target;
      if (!box.dataset.spotted) return;
      var row = box.closest('.find');
      box.disabled = true;
      fetch('/spotted/toggle/' + box.dataset.spotted, { method: 'POST' }).then(function (response) {
        if (!response.ok || response.redirected) throw new Error('not saved');
        return response.json();
      }).then(function (saved) {
        box.checked = saved.spotted;
      }).catch(function () {
        box.checked = !box.checked;
        say("That didn't save. Check your signal and try again.");
      }).then(function () {
        box.disabled = false;
        row.classList.toggle('seen', box.checked);
      });
    });
  }
})();
