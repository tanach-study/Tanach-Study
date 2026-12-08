// The top bar's signed-in links. A signed-in visitor (the ts_signed_in hint
// cookie, set on /accounts/ responses) sees "Today" and "My learning" in place
// of "Sign in", and the Today block on the home page its "your own Today page"
// link. It is read in the browser, so the cached page is the same for everyone
// and nothing is requested.
(function () {
  'use strict';
  if (document.cookie.split('; ').indexOf('ts_signed_in=1') === -1) {
    return;
  }
  document.querySelectorAll('[data-signed-out]').forEach(function (item) {
    item.hidden = true;
  });
  document.querySelectorAll('[data-signed-in]').forEach(function (item) {
    item.hidden = false;
  });
  var path = window.location.pathname;
  document.querySelectorAll('[data-front-door] a').forEach(function (link) {
    var href = link.getAttribute('href');
    if (href === path || (href !== '/' && href.length > 1 && path.indexOf(href) === 0)) {
      link.setAttribute('aria-current', 'page');
    }
  });
})();
