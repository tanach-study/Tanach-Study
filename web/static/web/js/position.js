/*
 * Tells the server how far a signed-in learner has listened to a recording, so
 * their Today page can offer to continue it (web/views/today.py) and the dock on
 * any of their devices resumes there (dock.js, dock-resume.js). Every page with the
 * dock loads it (web/partials/dock_scripts.html). The pages are cached and the same
 * for everyone; this goes through tsPrivate (private.js), which makes no request
 * at all for a visitor who is not signed in.
 *
 * It reports every 15 seconds while playing, on pause, at the end, after a seek
 * while paused, and when the
 * page is hidden or closed (a phone locked, a tab switched), so the place another
 * device picks up is the latest one. A place in the first seconds (Start over)
 * makes the server forget the old one.
 */
(function () {
  'use strict';

  var URL = '/accounts/position/';
  var EVERY_MS = 15000;

  // One request per recording at a time: a pause right after a periodic report
  // is sent when that one is done, so the last position always wins
  var busy = {};
  var again = {};

  function send(audio) {
    var recording = audio.getAttribute('data-recording');
    if (!window.tsPrivate || !recording || !isFinite(audio.duration) || audio.duration <= 0) {
      return;
    }
    if (busy[recording]) {
      again[recording] = audio;
      return;
    }
    busy[recording] = true;
    window.tsPrivate.post(URL, {
      recording: parseInt(recording, 10),
      position: Math.floor(audio.currentTime),
      duration: Math.floor(audio.duration)
    }, { keepalive: true }).then(function () {
      busy[recording] = false;
      var next = again[recording];
      again[recording] = null;
      if (next) {
        send(next);
      }
    });
  }

  document.querySelectorAll('audio[data-recording]').forEach(function (audio) {
    var last = 0;
    // The first report comes a period after playing starts, not at once: a recording
    // started at 0:00 while the dock is still asking where to resume it must not
    // make the server forget that place
    audio.addEventListener('play', function () { last = Date.now(); });
    audio.addEventListener('timeupdate', function () {
      var now = Date.now();
      if (now - last >= EVERY_MS) {
        last = now;
        send(audio);
      }
    });
    audio.addEventListener('pause', function () { send(audio); });
    audio.addEventListener('ended', function () { send(audio); });
    // Moved while paused (Start over, the slider): the new place is the one to keep
    audio.addEventListener('seeked', function () {
      if (audio.paused) {
        send(audio);
      }
    });
  });

  // Leaving or hiding the page: report what is playing (paused ones were reported)
  function leaving() {
    document.querySelectorAll('audio[data-recording]').forEach(function (audio) {
      if (!audio.paused) {
        send(audio);
      }
    });
  }
  window.addEventListener('pagehide', leaving);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') {
      leaving();
    }
  });
})();
