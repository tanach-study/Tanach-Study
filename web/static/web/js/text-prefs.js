/*
 * How the text of a perek is shown (spec 36): טעמים on or off, vowels on or off,
 * sections made visible, the whole perek as one block, one of four sizes, high
 * contrast, and the Hebrew / Hebrew-English / English layout.
 *
 * The page is the same for everyone and cached: it carries the Hebrew WITH
 * טעמים, and this script takes the marks off (U+0591-U+05AF; vowels are
 * U+05B0-U+05BD, U+05BF, U+05C1, U+05C2, U+05C4, U+05C5, U+05C7) when the learner
 * has them off, which is the default. Until it has run the Hebrew is hidden for
 * a moment (text.css), so the marks do not flash; with no script the page shows
 * them. The choices live in localStorage ("ts.text") and, signed in, on the
 * account (/accounts/preferences/), so the phone and the computer agree.
 *
 * Python mirrors of the two strip functions are tssite/library/mam.py
 * (strip_teamim, strip_nikud), and are tested on 50 verses.
 */
(function () {
  'use strict';

  var viewer = document.querySelector('[data-text-prefs]');
  if (!viewer) {
    return;
  }
  var KEY = 'ts.text';
  var TEAMIM = /[\u0591-\u05AF]/g;
  var NIKUD = /[\u05B0-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7]/g;
  var DEFAULTS = { teamim: false, nikud: true, size: 'm', layout: 'hebrew', high_contrast: false, sections: false, view: 'verse', words: false };
  var SIZES = ['s', 'm', 'l', 'xl'];
  var LAYOUTS = ['side', 'stacked', 'hebrew', 'english', 'linear'];
  var LANGUAGE_OF = { hebrew: 'heb', english: 'eng', side: 'par', stacked: 'par', linear: 'lin' };
  var api = window.tsPrivate;

  var toolbar = viewer.querySelector('[data-text-toolbar]');
  var prefs = copy(DEFAULTS);
  var saveTimer = null;
  var hebrewNodes = Array.prototype.slice.call(viewer.querySelectorAll('.he-text'));
  var originals = hebrewNodes.map(function (node) { return node.textContent; });

  function copy(o) {
    return JSON.parse(JSON.stringify(o));
  }

  // Only keys with a valid value are taken (a stale or hand-edited store must not break the page)
  function clean(raw) {
    var out = copy(DEFAULTS);
    if (!raw || typeof raw !== 'object') {
      return out;
    }
    ['teamim', 'nikud', 'high_contrast', 'sections', 'words'].forEach(function (k) {
      if (typeof raw[k] === 'boolean') { out[k] = raw[k]; }
    });
    if (SIZES.indexOf(raw.size) >= 0) { out.size = raw.size; }
    if (LAYOUTS.indexOf(raw.layout) >= 0) { out.layout = raw.layout; }
    if (raw.view === 'verse' || raw.view === 'perek') { out.view = raw.view; }
    return out;
  }

  function readLocal() {
    try {
      var raw = window.localStorage.getItem(KEY);
      return raw ? clean(JSON.parse(raw)) : null;
    } catch (e) {
      return null;
    }
  }

  function writeLocal() {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(prefs));
    } catch (e) {
      // Storage off: the choices last this page only
    }
  }

  // The marks a learner asked not to see are taken off the text; the text itself is untouched
  function shown(text) {
    if (!prefs.nikud) {
      return text.replace(TEAMIM, '').replace(NIKUD, '');
    }
    return prefs.teamim ? text : text.replace(TEAMIM, '');
  }

  function apply() {
    hebrewNodes.forEach(function (node, i) {
      var text = shown(originals[i]);
      if (node.textContent !== text) {
        node.textContent = text;
      }
    });
    viewer.setAttribute('data-size', prefs.size);
    viewer.setAttribute('data-view', prefs.view);
    // Linear English is for books that have it; elsewhere the Hebrew shows
    var layout = prefs.layout === 'linear' && !viewer.querySelector('[data-language-variant="lin"]') ? 'hebrew' : prefs.layout;
    viewer.setAttribute('data-layout', layout);
    viewer.setAttribute('data-words', prefs.words ? 'on' : 'off');
    viewer.setAttribute('data-sections', prefs.sections ? 'on' : 'off');
    viewer.setAttribute('data-contrast', prefs.high_contrast ? 'high' : 'normal');
    // The verse-by-verse layouts: the one chosen is shown, the others hidden
    var language = LANGUAGE_OF[layout];
    Array.prototype.forEach.call(viewer.querySelectorAll('[data-language-variant]'), function (variant) {
      variant.hidden = variant.getAttribute('data-language-variant') !== language;
    });
    var whole = viewer.querySelector('[data-perek-view]');
    if (whole) {
      whole.hidden = prefs.view !== 'perek';
    }
    if (toolbar) {
      setBox('teamim', prefs.teamim);
      setBox('nikud', prefs.nikud);
      setBox('sections', prefs.sections);
      setBox('view', prefs.view === 'perek');
      setBox('stacked', layout === 'stacked');
      setBox('words', prefs.words);
      setBox('linear', layout === 'linear');
      setBox('high_contrast', prefs.high_contrast);
      var teamimBox = toolbar.querySelector('[data-pref="teamim"]');
      if (teamimBox) { teamimBox.disabled = !prefs.nikud; }
      var stackedField = toolbar.querySelector('[data-stacked-field]');
      if (stackedField) { stackedField.hidden = LANGUAGE_OF[layout] !== 'par'; }
      Array.prototype.forEach.call(toolbar.querySelectorAll('.size-btn'), function (button) {
        button.setAttribute('aria-checked', button.getAttribute('data-size') === prefs.size ? 'true' : 'false');
      });
    }
    viewer.classList.add('text-ready');
  }

  function setBox(name, value) {
    var box = toolbar.querySelector('[data-pref="' + name + '"]');
    if (box) {
      box.checked = value;
    }
  }

  function save() {
    writeLocal();
    window.clearTimeout(saveTimer);
    if (api) {
      saveTimer = window.setTimeout(function () {
        api.post('/accounts/preferences/', { text: prefs });
      }, 600);
    }
  }

  // The language buttons (site.js shows the variant); remember which was picked
  document.addEventListener('click', function (event) {
    var button = event.target.closest && event.target.closest('[data-action="select-language"]');
    if (!button || !viewer.contains(button)) {
      return;
    }
    var picked = { heb: 'hebrew', par: prefs.layout === 'stacked' ? 'stacked' : 'side', eng: 'english' }[button.getAttribute('data-language')];
    if (picked) {
      prefs.layout = picked;
      apply();
      save();
    }
  });

  if (toolbar) {
    toolbar.addEventListener('change', function (event) {
      var name = event.target.getAttribute('data-pref');
      var on = event.target.checked;
      if (name === 'view') {
        prefs.view = on ? 'perek' : 'verse';
      } else if (name === 'linear') {
        prefs.layout = on ? 'linear' : 'hebrew';
      } else if (name === 'stacked') {
        prefs.layout = on ? 'stacked' : 'side';
      } else if (name in prefs) {
        prefs[name] = on;
      }
      apply();
      save();
    });
    toolbar.addEventListener('click', function (event) {
      var button = event.target.closest('.size-btn');
      if (button) {
        prefs.size = button.getAttribute('data-size');
        apply();
        save();
      }
    });
  }

  var local = readLocal();
  if (local) {
    prefs = local;
  }
  apply();

  // Signed in: the choices saved on the account win, so the phone and the computer agree
  if (api) {
    api.get('/accounts/preferences/').then(function (reply) {
      if (reply && reply.text) {
        prefs = clean(reply.text);
        writeLocal();
        apply();
      } else if (local) {
        save();
      }
    });
  }
})();
