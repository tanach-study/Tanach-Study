/*
 * Tells the server how far a signed-in learner has listened to a recording, so
 * their Today page can offer to continue it (web/views/today.py). The perek
 * pages are cached and the same for everyone; this goes through tsPrivate
 * (private.js), which makes no request at all for a visitor who is not signed in.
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
    // The dock's audio outlives page swaps, and this script runs again on each one
    if (audio.tsPositionBound) {
      return;
    }
    audio.tsPositionBound = true;
    var last = 0;
    audio.addEventListener('timeupdate', function () {
      var now = Date.now();
      if (now - last >= EVERY_MS) {
        last = now;
        send(audio);
      }
    });
    audio.addEventListener('pause', function () { send(audio); });
    audio.addEventListener('ended', function () { send(audio); });
  });
})();
