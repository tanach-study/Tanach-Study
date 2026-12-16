/*
 * The player dock's two settings (web/static/web/js/dock.js), kept apart from the
 * one "ts.dock" record so that nothing here can break it.
 *
 * - Speed: the visitor's playback speed, under "ts.speed" in localStorage, one of
 *   the speeds the dock offers. It is a preference, so it is kept across visits.
 * - Sleep timer: when to stop, under "ts.sleep" in sessionStorage (this tab only),
 *   so the timer carries on across the page loads of one visit and is forgotten
 *   with the tab. It is either a time ("until") or "end" (stop at the end of the
 *   recording that is playing).
 *
 * Every read validates the value and deletes it if it is not valid. Plain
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
  var SLEEP_KEY = 'ts.sleep';
  var SPEEDS = [0.5, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2];
  var SLEEP_MINUTES = [5, 10, 15, 30, 45, 60];
  var MAX_SLEEP_MS = 60 * 60 * 1000;
  var MAX_SKEW_MS = 5 * 60 * 1000;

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

  // The timer: {end: true}, {until: ms since 1970}, or null (none, or not valid and deleted)
  function readSleep(area, now) {
    var raw = get(area, SLEEP_KEY);
    if (raw === null) {
      return null;
    }
    var timer = null;
    if (raw === 'end') {
      timer = { end: true };
    } else if (/^[0-9]{10,15}$/.test(raw)) {
      var until = Number(raw);
      if (until > now && until <= now + MAX_SLEEP_MS + MAX_SKEW_MS) {
        timer = { until: until };
      }
    }
    if (!timer) {
      remove(area, SLEEP_KEY);
    }
    return timer;
  }

  // minutes: one of SLEEP_MINUTES, or 'end'. Returns the timer that was set, or null.
  function startSleep(area, minutes, now) {
    if (minutes === 'end') {
      set(area, SLEEP_KEY, 'end');
      return { end: true };
    }
    if (SLEEP_MINUTES.indexOf(minutes) < 0) {
      return null;
    }
    var until = now + minutes * 60 * 1000;
    set(area, SLEEP_KEY, String(until));
    return { until: until };
  }

  function clearSleep(area) {
    remove(area, SLEEP_KEY);
  }

  return {
    SPEED_KEY: SPEED_KEY,
    SLEEP_KEY: SLEEP_KEY,
    SPEEDS: SPEEDS,
    SLEEP_MINUTES: SLEEP_MINUTES,
    readSpeed: readSpeed,
    writeSpeed: writeSpeed,
    readSleep: readSleep,
    startSleep: startSleep,
    clearSleep: clearSleep
  };
});
