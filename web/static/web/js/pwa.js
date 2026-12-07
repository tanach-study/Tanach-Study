/*
 * Make the site installable: register the service worker (/sw.js) and, on the
 * learner's pages, offer to add the app to the home screen.
 *
 * The banner ([data-install]) appears only where the page has one (the
 * learner's pages), only when the browser can install (Chrome and Edge fire
 * beforeinstallprompt; iPhone Safari gets a one-line how-to), never inside the
 * installed app, and not again once dismissed.
 */
(function () {
  'use strict';

  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function () {});
    });
  }

  var DISMISSED = 'ts-install-dismissed';
  var banner = document.querySelector('[data-install]');
  if (!banner) {
    return;
  }
  var installed = window.matchMedia('(display-mode: standalone)').matches ||
    window.navigator.standalone === true;
  var dismissed = false;
  try {
    dismissed = window.localStorage.getItem(DISMISSED) === '1';
  } catch (e) {
    dismissed = false;
  }
  if (installed || dismissed) {
    return;
  }

  var button = banner.querySelector('[data-install-button]');
  var close = banner.querySelector('[data-install-close]');
  var ios = banner.querySelector('[data-install-ios]');
  var deferred = null;

  close.addEventListener('click', function () {
    banner.hidden = true;
    try {
      window.localStorage.setItem(DISMISSED, '1');
    } catch (e) { /* private mode */ }
  });

  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferred = event;
    button.hidden = false;
    banner.hidden = false;
  });

  button.addEventListener('click', function () {
    if (!deferred) {
      return;
    }
    deferred.prompt();
    deferred.userChoice.then(function () {
      deferred = null;
      banner.hidden = true;
    });
  });

  window.addEventListener('appinstalled', function () { banner.hidden = true; });

  var isIos = /iphone|ipad|ipod/i.test(window.navigator.userAgent) &&
    !/crios|fxios/i.test(window.navigator.userAgent);
  if (isIos) {
    ios.hidden = false;
    banner.hidden = false;
  }
})();
