/* Spec 72: copy a group's invite link. */
(function () {
  'use strict';
  var button = document.querySelector('[data-copy-invite]');
  var field = document.querySelector('[data-invite-url]');
  if (!button || !field) {
    return;
  }
  button.addEventListener('click', function () {
    var done = function () { button.textContent = 'Copied ✓'; };
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(field.value).then(done, function () {
        field.select();
      });
    } else {
      field.select();
      document.execCommand('copy');
      done();
    }
  });
})();
