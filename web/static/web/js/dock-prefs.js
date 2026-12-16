/*
 * The player dock's playback speed (web/static/web/js/dock.js), kept apart from the
 * one "ts.dock" record so that nothing here can break it.
 *
 * The visitor's speed is stored under "ts.speed" in localStorage, one of the speeds
 * the dock offers. It is a preference, so it is kept across visits. Every read
 * validates the value and deletes it if it is not valid. Plain
 * JavaScript that runs in the page (window.tsDockPrefs) and under Node for the
 * tests in web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.tsDockPrefs = api;
  }
})(this, function () {
  'use strict';

  var SPEED_KEY = 'ts.speed';
  var SPEEDS = [0.5, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];

  function get(area, key) {
    try {
      return area ? area.getItem(key) : null;
    } catch (e) {
      return null;
    }
  }

  function set(area, key, value) {
    try {
      if (area) {
        area.setItem(key, value);
      }
    } catch (e) {
      // Storage is blocked or full: the setting is simply not remembered
    }
  }

  function remove(area, key) {
    try {
      if (area) {
        area.removeItem(key);
      }
    } catch (e) {
      // Nothing to remove from
    }
  }

  // The saved speed, or 1 (and the bad value deleted) when there is none or it is not an offered speed
  function readSpeed(area) {
    var raw = get(area, SPEED_KEY);
    if (raw === null) {
      return 1;
    }
    var speed = SPEEDS.indexOf(Number(raw)) >= 0 && /^[0-9.]{1,4}$/.test(raw) ? Number(raw) : null;
    if (speed === null) {
      remove(area, SPEED_KEY);
      return 1;
    }
    return speed;
  }

  function writeSpeed(area, speed) {
    if (SPEEDS.indexOf(speed) < 0) {
      return false;
    }
    set(area, SPEED_KEY, String(speed));
    return true;
  }

  return {
    SPEED_KEY: SPEED_KEY,
    SPEEDS: SPEEDS,
    readSpeed: readSpeed,
    writeSpeed: writeSpeed
  };
});
