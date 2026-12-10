// The mobile menu button, and the forms (there is no mail service yet).
(function () {
  var header = document.querySelector('.site-header');
  var button = header.querySelector('.menu-button');
  button.addEventListener('click', function () {
    var open = header.classList.toggle('open');
    button.setAttribute('aria-expanded', open ? 'true' : 'false');
  });

  // Someone signed in (the ts_signed_in hint cookie, set on /accounts/
  // responses) sees "Today" in place of "Sign In". It is read in the browser,
  // so the cached page stays the same for everyone and nothing is requested.
  if (document.cookie.split('; ').indexOf('ts_signed_in=1') !== -1) {
    header.querySelectorAll('a[href="/accounts/login/"]').forEach(function (link) {
      link.textContent = 'Today';
      link.setAttribute('href', '/accounts/today/');
      if (window.location.pathname.indexOf('/accounts/today/') === 0) {
        link.setAttribute('aria-current', 'page');
      }
    });
  }

  document.querySelectorAll('form.form').forEach(function (form) {
    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var to = form.dataset.mailto;
      if (!to) return; // Sign Up and the Emunah Study list do nothing yet
      var v = function (name) { return form.elements[name].value.trim(); };
      var body = v('message') + '\n\n' + v('first') + ' ' + v('last') + '\n' + v('email');
      window.location.href = 'mailto:' + to + '?subject=' + encodeURIComponent(v('subject')) + '&body=' + encodeURIComponent(body);
    });
  });
})();
