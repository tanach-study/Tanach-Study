/*
 * ניקוד (vowels) and טעמים (cantillation) on or off for the Hebrew of a perek.
 *
 * The page is the same for everyone (CloudFront caches it) and carries the
 * Hebrew with both sets of marks. This script takes off the ones the reader has
 * switched off, by removing characters from the text it was given; it never
 * changes a letter. Defaults: ניקוד on, טעמים off. The choice is kept in
 * localStorage ("ts.text") so it follows the reader from page to page. With no
 * script, or with storage blocked, the text is shown as published.
 *
 * Unicode: "טעמים off" removes U+0591-U+05AF (the cantillation marks), U+05BD
 * (meteg/silluq), U+05C0 (paseq) and U+034F (the joiner that orders marks);
 * "ניקוד off" also removes the vowels U+05B0-U+05BC, U+05BF, U+05C1, U+05C2,
 * U+05C4, U+05C5 and U+05C7. The maqaf (U+05BE) and sof pasuk (U+05C3) always
 * stay. With ניקוד off the טעמים go too. tssite/library/texts.py has the same
 * sets (strip_teamim, strip_nikud) and a test keeps the two in step.
 */
(function () {
  'use strict';

  var viewer = document.querySelector('[data-text-prefs]');
  if (!viewer) {
    return;
  }
  var KEY = 'ts.text';
  var TEAMIM = /[\u0591-\u05af\u05bd\u05c0\u034f]/g;
  var NIKUD = /[\u05b0-\u05bc\u05bf\u05c1\u05c2\u05c4\u05c5\u05c7]/g;
  var prefs = { nikud: true, teamim: false };
  var nodes = Array.prototype.slice.call(viewer.querySelectorAll('.he-text'));
  var originals = nodes.map(function (node) { return node.textContent; });
  var toolbar = viewer.querySelector('[data-text-toolbar]');

  function load() {
    try {
      var raw = JSON.parse(window.localStorage.getItem(KEY));
      if (raw && typeof raw.nikud === 'boolean') { prefs.nikud = raw.nikud; }
      if (raw && typeof raw.teamim === 'boolean') { prefs.teamim = raw.teamim; }
    } catch (e) {
      // No storage, or a bad value: keep the defaults
    }
  }

  function save() {
    try {
      window.localStorage.setItem(KEY, JSON.stringify(prefs));
    } catch (e) {
      // The choice then lasts for this page only
    }
  }

  // Taking a paseq out leaves two spaces where it stood between words
  function shown(text) {
    if (prefs.nikud && prefs.teamim) {
      return text;
    }
    var plain = text.replace(TEAMIM, '').replace(/ {2,}/g, ' ').trim();
    return prefs.nikud ? plain : plain.replace(NIKUD, '');
  }

  function apply() {
    nodes.forEach(function (node, i) {
      var text = shown(originals[i]);
      if (node.textContent !== text) {
        node.textContent = text;
      }
    });
    if (toolbar) {
      toolbar.querySelector('[data-pref="nikud"]').checked = prefs.nikud;
      var teamim = toolbar.querySelector('[data-pref="teamim"]');
      teamim.checked = prefs.teamim && prefs.nikud;
      teamim.disabled = !prefs.nikud;
    }
    viewer.setAttribute('data-ready', '');
  }

  load();
  if (toolbar) {
    toolbar.hidden = false;
    toolbar.addEventListener('change', function (event) {
      var key = event.target.getAttribute('data-pref');
      if (key === 'nikud' || key === 'teamim') {
        prefs[key] = event.target.checked;
        save();
        apply();
      }
    });
  }
  apply();
})();
