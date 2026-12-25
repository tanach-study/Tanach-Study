/*
 * How the reader wants the Hebrew text shown: ניקוד (vowels) and טעמים
 * (cantillation) on or off, and, on the Tanach perek page, the layout: pasuk by
 * pasuk, or the whole perek as running text.
 *
 * The page is the same for everyone (CloudFront caches it) and carries the
 * Hebrew with both sets of marks, in both layouts' markup. This script takes off
 * the marks the reader has switched off, by removing characters from the text it
 * was given (it never changes a letter), and sets data-text-layout on the viewer
 * where the page offers layouts (its [data-text-prefs] has data-text-layout); CSS does
 * the rest. Defaults: ניקוד on, טעמים off, pasuk by
 * pasuk. The choices are kept in localStorage ("ts.text", one record) so they
 * follow the reader from page to page. With no script, or with storage blocked,
 * the text is shown as published, pasuk by pasuk.
 *
 * Unicode: "טעמים off" removes U+0591-U+05AF (the cantillation marks), U+05BD
 * (meteg/silluq), U+05C0 (paseq) and U+034F (the joiner that orders marks);
 * "ניקוד off" also removes the vowels U+05B0-U+05BC, U+05BF, U+05C1, U+05C2,
 * U+05C4, U+05C5 and U+05C7. The maqaf (U+05BE) and sof pasuk (U+05C3) always
 * stay. With ניקוד off the טעמים go too. tssite/library/texts.py has the same
 * sets (strip_teamim, strip_nikud) and a test keeps the two in step.
 *
 * Plain JavaScript: in the page it wires up the toolbar; under Node it exports the
 * pure parts for the tests in web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    api.start(root.document, safeStorage(root));
  }

  function safeStorage(win) {
    try {
      return win.localStorage;
    } catch (e) {
      return null;
    }
  }
})(this, function () {
  'use strict';

  var KEY = 'ts.text';
  var TEAMIM = /[\u0591-\u05af\u05bd\u05c0\u034f]/g;
  var NIKUD = /[\u05b0-\u05bc\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7]/g;
  var LAYOUTS = ['pasuk', 'perek'];

  function defaults() {
    return { nikud: true, teamim: false, layout: 'pasuk' };
  }

  // The saved record (a JSON string, or null), read field by field: a field
  // that is missing or not valid keeps its default, so one bad value never
  // loses the others
  function parse(raw) {
    var prefs = defaults();
    var saved = null;
    try {
      saved = JSON.parse(raw);
    } catch (e) {
      return prefs;
    }
    if (!saved || typeof saved !== 'object') {
      return prefs;
    }
    if (typeof saved.nikud === 'boolean') { prefs.nikud = saved.nikud; }
    if (typeof saved.teamim === 'boolean') { prefs.teamim = saved.teamim; }
    if (LAYOUTS.indexOf(saved.layout) >= 0) { prefs.layout = saved.layout; }
    return prefs;
  }

  function serialize(prefs) {
    return JSON.stringify({ nikud: prefs.nikud, teamim: prefs.teamim, layout: prefs.layout });
  }

  // The text with the marks the reader switched off taken out. Taking a paseq
  // out leaves two spaces where it stood between words.
  function shown(text, prefs) {
    if (prefs.nikud && prefs.teamim) {
      return text;
    }
    var plain = text.replace(TEAMIM, '').replace(/ {2,}/g, ' ').trim();
    return prefs.nikud ? plain : plain.replace(NIKUD, '');
  }

  function start(doc, storage) {
    var viewer = doc.querySelector('[data-text-prefs]');
    if (!viewer) {
      return;
    }
    var nodes = Array.prototype.slice.call(viewer.querySelectorAll('.he-text'));
    var originals = nodes.map(function (node) { return node.textContent; });
    var toolbar = viewer.querySelector('[data-text-toolbar]');
    var layoutTarget = viewer.hasAttribute('data-text-layout') ? viewer : null;
    var prefs = defaults();

    try {
      prefs = parse(storage ? storage.getItem(KEY) : null);
    } catch (e) {
      // Storage refused the read: keep the defaults
    }

    function save() {
      try {
        if (storage) { storage.setItem(KEY, serialize(prefs)); }
      } catch (e) {
        // The choice then lasts for this page only
      }
    }

    function apply() {
      nodes.forEach(function (node, i) {
        var text = shown(originals[i], prefs);
        if (node.textContent !== text) {
          node.textContent = text;
        }
      });
      if (layoutTarget) {
        layoutTarget.setAttribute('data-text-layout', prefs.layout);
      }
      if (toolbar) {
        toolbar.querySelector('[data-pref="nikud"]').checked = prefs.nikud;
        var teamim = toolbar.querySelector('[data-pref="teamim"]');
        teamim.checked = prefs.teamim && prefs.nikud;
        teamim.disabled = !prefs.nikud;
        Array.prototype.forEach.call(toolbar.querySelectorAll('[data-pref="layout"]'), function (radio) {
          radio.checked = radio.value === prefs.layout;
        });
      }
      viewer.setAttribute('data-ready', '');
    }

    if (toolbar) {
      toolbar.hidden = false;
      toolbar.addEventListener('change', function (event) {
        var key = event.target.getAttribute('data-pref');
        if (key === 'nikud' || key === 'teamim') {
          prefs[key] = event.target.checked;
        } else if (key === 'layout' && LAYOUTS.indexOf(event.target.value) >= 0) {
          prefs.layout = event.target.value;
        } else {
          return;
        }
        save();
        apply();
      });
    }
    apply();
  }

  return { KEY: KEY, LAYOUTS: LAYOUTS, defaults: defaults, parse: parse, serialize: serialize, shown: shown, start: start };
});
