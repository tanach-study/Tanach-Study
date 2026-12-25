// The header's Sign in button, for a visitor who is already signed in: the
// ts_signed_in hint cookie (set on /accounts/ responses, no secret in it) turns
// it into "Account", linking to the account page. The cached page is the same
// for everyone; only the browser changes it, and nothing is requested.
(function () {
  'use strict';
  if (document.cookie.split('; ').indexOf('ts_signed_in=1') === -1) {
    return;
  }
  document.querySelectorAll('.top-menu-sign-in').forEach(function (link) {
    link.textContent = link.dataset.signedInLabel;
    link.setAttribute('href', link.dataset.signedInHref);
  });
})();
