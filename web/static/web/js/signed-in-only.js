/*
 * Show the links marked [data-signed-in-only] (such as "Add to my schedule" in
 * the library) to a signed-in learner. The page is the same for everyone and
 * cached, so they start hidden; nobody signed in: nothing is requested (see
 * private.js).
 */
(function () {
  'use strict';

  var api = window.tsPrivate;
  var links = document.querySelectorAll('[data-signed-in-only]');
  if (!api || !links.length) {
    return;
  }
  api.whoami().then(function (who) {
    if (!who || !who.signed_in) {
      return;
    }
    Array.prototype.forEach.call(links, function (link) {
      link.hidden = false;
    });
  });
})();
