/* The perek page: on a phone the Listen / Read (/ Watch, when the perek has a
   video) tabs show one panel at a time; #listen, #read or #watch in the address
   picks one. Without script every panel shows. */
(function () {
  'use strict';
  var tabs = document.querySelector('[data-perek-tabs]');
  var hub = document.querySelector('[data-perek-hub]');
  if (!tabs || !hub) { return; }
  var buttons = Array.prototype.slice.call(tabs.querySelectorAll('[role="tab"]'));
  tabs.hidden = false;

  function select(view, focus) {
    var picked = null;
    buttons.forEach(function (button) {
      var on = button.getAttribute('data-view') === view;
      button.setAttribute('aria-selected', on ? 'true' : 'false');
      button.setAttribute('tabindex', on ? '0' : '-1');
      if (on) { picked = button; }
    });
    hub.setAttribute('data-view', view);
    if (focus && picked) { picked.focus(); }
  }

  buttons.forEach(function (button, index) {
    button.addEventListener('click', function () {
      var view = button.getAttribute('data-view');
      select(view, false);
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, '', '#' + view);
      }
    });
    button.addEventListener('keydown', function (event) {
      var step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
      if (!step) { return; }
      event.preventDefault();
      select(buttons[(index + step + buttons.length) % buttons.length].getAttribute('data-view'), true);
    });
  });

  var views = buttons.map(function (button) { return button.getAttribute('data-view'); });
  var hash = window.location.hash.replace('#', '');
  if (views.indexOf(hash) !== -1) { select(hash, false); }
})();
