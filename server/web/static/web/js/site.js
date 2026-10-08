/*
 * Behavior for the public site, replacing the React components of the old
 * Gatsby site. Plain JavaScript, no build step.
 *
 * Pages are server-rendered with every variant of a selection (part,
 * language, audio/video) already in the HTML; these scripts only show and
 * hide them.
 */
(function () {
  'use strict';

  // Mobile navigation: the menu icon toggles the full-screen menu.
  function initMobileNav() {
    var nav = document.getElementById('tsnav');
    var list = document.getElementById('nav-list');
    var activator = document.getElementById('mobile-activator');
    if (!nav || !list || !activator) {
      return;
    }
    activator.addEventListener('click', function () {
      nav.classList.toggle('is-active');
      list.classList.toggle('is-active');
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    initMobileNav();
  });
})();
