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
 * Unicode: טעמים are U+0591-U+05AF; ניקוד is U+05B0-U+05BD, U+05BF, U+05C1,
 * U+05C2, U+05C4, U+05C5 and U+05C7. The maqaf (U+05BE), paseq (U+05C0) and
 * sof pasuk (U+05C3) are punctuation and always stay. With ניקוד off the
 * טעמים go too, because the marks sit on the vowels' letters.
 */
(function () {
  'use strict';

  var viewer = document.querySelector('[data-text-prefs]');
  if (!viewer) {
    return;
  }
  var KEY = 'ts.text';
  var TEAMIM = /[֑-֯]/g;
  var NIKUD = /[ְ-ׇֽֿׁׂׅׄ]/g;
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

  function shown(text) {
    if (!prefs.nikud) {
      return text.replace(TEAMIM, '').replace(NIKUD, '');
    }
    return prefs.teamim ? text : text.replace(TEAMIM, '');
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
