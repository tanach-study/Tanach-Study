/*
 * The Diaspora / Israel switch of the daily parasha (/parasha-study/daily/).
 *
 * Both calendars are already in the page; the switch only shows one and hides the
 * other, and keeps ?calendar= in the address so a shared link keeps the choice.
 * Nothing is stored (no cookie, no localStorage). Without JavaScript the switch is
 * a plain form that reloads the page with the chosen ?calendar=.
 *
 * Plain JavaScript that runs in the page and under Node for web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.tsDailyParasha = api;
    if (typeof document !== 'undefined') {
      document.addEventListener('DOMContentLoaded', function () { api.init(document, root); });
    }
  }
})(this, function () {
  'use strict';

  var CALENDARS = ['diaspora', 'israel'];

  // The calendar a ?calendar= value names; anything else is the diaspora's
  function calendarOf(value) {
    return value === 'israel' ? 'israel' : 'diaspora';
  }

  // The query string of `search` with calendar set, other parameters kept
  function searchWith(search, calendar) {
    var params = new URLSearchParams(search || '');
    params.set('calendar', calendarOf(calendar));
    return '?' + params.toString();
  }

  function show(doc, calendar) {
    var panels = doc.querySelectorAll('[data-calendar-panel]');
    for (var i = 0; i < panels.length; i++) {
      panels[i].hidden = panels[i].getAttribute('data-calendar-panel') !== calendar;
    }
  }

  function init(doc, win) {
    var form = doc.querySelector('[data-calendar-switch]');
    if (!form) { return; }
    var inputs = form.querySelectorAll('input[name="calendar"]');
    for (var i = 0; i < inputs.length; i++) {
      inputs[i].addEventListener('change', function (event) {
        var calendar = calendarOf(event.target.value);
        show(doc, calendar);
        if (win.history && win.history.replaceState) {
          win.history.replaceState(null, '', win.location.pathname + searchWith(win.location.search, calendar) + win.location.hash);
        }
      });
    }
  }

  return { CALENDARS: CALENDARS, calendarOf: calendarOf, searchWith: searchWith, show: show, init: init };
});
