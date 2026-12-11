/* The perek page: on a phone the Listen / Read tabs show one panel at a time
   (#listen and #read in the address pick one). Without script both panels show. */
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

  var hash = window.location.hash.replace('#', '');
  if (hash === 'read' || hash === 'listen') { select(hash, false); }
})();
