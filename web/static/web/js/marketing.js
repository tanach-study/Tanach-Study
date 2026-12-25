// The forms (there is no mail service yet).
(function () {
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
