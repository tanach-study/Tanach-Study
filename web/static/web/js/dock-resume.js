/*
 * Resuming on any device: the rules the dock (dock.js) uses to pick between the
 * place it remembers on this device (dock-store.js) and the place a signed-in
 * learner last reached anywhere, which the server keeps (GET /accounts/position/,
 * written by position.js).
 *
 * - A recording the dock does not hold starts at the server's place, if there is one.
 * - A recording the dock holds keeps this device's place unless the server's place
 *   is newer (by more than MARGIN_MS) and different (by at least MIN_GAP seconds).
 *   That is the case "listened on the phone, came back to the laptop".
 * - Times are compared as ages. The server sends its clock (`now`) with each place's
 *   `updated`, so `now - updated` is how long ago it was saved, whatever this
 *   device's clock says; that age is turned into this device's clock on arrival.
 *
 * Plain JavaScript that runs in the page (window.tsDockResume) and under Node for
 * the tests in web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.tsDockResume = api;
  }
})(this, function () {
  'use strict';

  var URL = '/accounts/position/';
  var MAX_IDS = 50; // the server answers about this many at most
  var MARGIN_MS = 3000; // the server's copy of this device's own last save lags a little
  var MIN_GAP = 3; // seconds: closer than this is the same place
  var MAX_SECONDS = 24 * 60 * 60;

  function isCount(value, max) {
    return typeof value === 'number' && isFinite(value) && value >= 0 && value <= max;
  }

  // The recording ids to ask about: digits only, each once, at most MAX_IDS
  function ids(list) {
    var seen = {};
    var out = [];
    (list || []).forEach(function (id) {
      var text = String(id || '');
      if (/^\d{1,12}$/.test(text) && !seen[text] && out.length < MAX_IDS) {
        seen[text] = true;
        out.push(text);
      }
    });
    return out;
  }

  function query(list) {
    var wanted = ids(list);
    return wanted.length ? URL + '?recordings=' + wanted.join(',') : '';
  }

  // The server's answer as {id: {position, duration, at}}, `at` on this device's clock.
  // Anything malformed is left out.
  function places(answer, localNow) {
    var out = {};
    if (!answer || typeof answer !== 'object' || !isCount(answer.now, Infinity) ||
        !answer.positions || typeof answer.positions !== 'object') {
      return out;
    }
    Object.keys(answer.positions).forEach(function (id) {
      var p = answer.positions[id];
      if (!/^\d{1,12}$/.test(id) || !p || typeof p !== 'object' ||
          !isCount(p.position, MAX_SECONDS) || !isCount(p.duration, MAX_SECONDS) ||
          p.duration <= 0 || p.position >= p.duration || !isCount(p.updated, Infinity)) {
        return;
      }
      var age = Math.max(0, answer.now - p.updated);
      out[id] = { position: p.position, duration: p.duration, at: localNow - age };
    });
    return out;
  }

  // Where a recording the dock does not hold yet should start: the saved place, or 0
  function startAt(place) {
    return place ? place.position : 0;
  }

  // Should the dock move from this device's place (`position`, written at `localAt`
  // on this device's clock) to the server's `place`?
  function prefer(place, localAt, position) {
    if (!place || !isCount(localAt, Infinity) || !isCount(position, MAX_SECONDS)) {
      return false;
    }
    return place.at > localAt + MARGIN_MS && Math.abs(place.position - position) >= MIN_GAP;
  }

  return {
    URL: URL,
    MAX_IDS: MAX_IDS,
    MARGIN_MS: MARGIN_MS,
    MIN_GAP: MIN_GAP,
    ids: ids,
    query: query,
    places: places,
    startAt: startAt,
    prefer: prefer
  };
});
