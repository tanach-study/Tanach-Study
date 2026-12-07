/*
 * The תיקון view (spec 37): on a phone one column at a time with a big toggle
 * ("Show vowels and טעמים" / "Show the plain letters"); on a wide screen both
 * columns, with a button to swap their sides. Nothing is saved or sent.
 */
(function () {
  'use strict';

  var columns = document.querySelector('[data-columns]');
  if (!columns) {
    return;
  }
  var toggle = document.querySelector('[data-tikkun-toggle]');
  var flip = document.querySelector('[data-tikkun-flip]');

  if (toggle) {
    toggle.addEventListener('click', function () {
      var showing = columns.getAttribute('data-show') === 'plain' ? 'marks' : 'plain';
      columns.setAttribute('data-show', showing);
      toggle.setAttribute('aria-pressed', showing === 'marks' ? 'true' : 'false');
      toggle.textContent = showing === 'marks' ? 'Show the plain letters' : 'Show vowels and טעמים';
    });
  }
  if (flip) {
    flip.addEventListener('click', function () {
      var on = columns.hasAttribute('data-flipped');
      if (on) {
        columns.removeAttribute('data-flipped');
      } else {
        columns.setAttribute('data-flipped', '');
      }
      flip.setAttribute('aria-pressed', on ? 'false' : 'true');
    });
  }
})();
