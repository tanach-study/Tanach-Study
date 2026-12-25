/* The perek page. On a phone the Listen / Read (/ Watch, when the perek has a
   video) tabs show one panel at a time. On a desktop the rail beside the text
   has a Listen / Watch switch when there is a video, and opens on Listen.
   #listen, #read or #watch in the address picks one. Without script every
   panel shows. */
(function () {
  'use strict';
  var hub = document.querySelector('[data-perek-hub]');
  if (!hub) { return; }

  // One tab list: `target` carries the chosen view in `attribute`.
  function tablist(list, target, attribute) {
    var buttons = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
    var views = buttons.map(function (button) { return button.getAttribute('data-view'); });
    list.hidden = false;

    function select(view, focus) {
      if (views.indexOf(view) === -1) { return false; }
      buttons.forEach(function (button) {
        var on = button.getAttribute('data-view') === view;
        button.setAttribute('aria-selected', on ? 'true' : 'false');
        button.setAttribute('tabindex', on ? '0' : '-1');
        if (on && focus) { button.focus(); }
      });
      target.setAttribute(attribute, view);
      return true;
    }

    buttons.forEach(function (button, index) {
      button.addEventListener('click', function () {
        var view = button.getAttribute('data-view');
        pick(view);
        if (window.history && window.history.replaceState) {
          window.history.replaceState(null, '', '#' + view);
        }
      });
      button.addEventListener('keydown', function (event) {
        var step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
        if (!step) { return; }
        event.preventDefault();
        var view = views[(index + step + views.length) % views.length];
        select(view, true);
        pick(view);
      });
    });
    return select;
  }

  var lists = [];
  var tabs = document.querySelector('[data-perek-tabs]');
  var rail = document.querySelector('[data-rail]');
  var railTabs = document.querySelector('[data-rail-tabs]');
  if (tabs) { lists.push(tablist(tabs, hub, 'data-view')); }
  if (rail && railTabs) { lists.push(tablist(railTabs, rail, 'data-rail-view')); }

  // Keep the phone tabs and the rail switch on the same choice where they share it.
  function pick(view) {
    lists.forEach(function (select) { select(view, false); });
  }

  var hash = window.location.hash.replace('#', '');
  if (hash) { pick(hash); }
})();
