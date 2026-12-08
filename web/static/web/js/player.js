/*
 * Player controls on every page (templates/web/partials/player_controls.html):
 * back and forward 15 seconds, a playback speed remembered in this browser
 * (localStorage "ts.speed"), a sleep timer and the Media Session API so lock
 * screens and headphones can skip too. Nothing is sent to the server.
 *
 * Add ?sleeptest=1 to any page to get a 10-second sleep option for checking
 * the timer by hand.
 */
(function () {
  'use strict';

  var SKIP = 15;
  var SPEED_KEY = 'ts.speed';
  var FADE_MS = 4000;

  function each(nodeList, callback) {
    Array.prototype.forEach.call(nodeList, callback);
  }

  function allAudio() {
    return document.querySelectorAll('audio');
  }

  // The <audio> a control belongs to: the nearest one above it in the page
  function audioFor(el) {
    var node = el.parentElement;
    while (node && !node.querySelector('audio')) {
      node = node.parentElement;
    }
    return node ? node.querySelector('audio') : null;
  }

  function controlsFor(audio) {
    var node = audio.parentElement;
    while (node && !node.querySelector('[data-player-controls]')) {
      node = node.parentElement;
    }
    return node ? node.querySelector('[data-player-controls]') : null;
  }

  // --- Speed ---------------------------------------------------------------

  function storedSpeed() {
    try {
      var value = parseFloat(window.localStorage.getItem(SPEED_KEY));
      return value >= 0.25 && value <= 4 ? value : 1;
    } catch (e) {
      return 1;
    }
  }

  function storeSpeed(value) {
    try {
      window.localStorage.setItem(SPEED_KEY, String(value));
    } catch (e) {
      // Private browsing or storage switched off: the speed lasts this page only
    }
  }

  function applySpeed(speed) {
    each(allAudio(), function (audio) {
      audio.playbackRate = speed;
      audio.defaultPlaybackRate = speed;
    });
    each(document.querySelectorAll('[data-action="change-speed"]'), function (select) {
      var match = false;
      each(select.options, function (option) {
        if (parseFloat(option.value) === speed) {
          select.value = option.value;
          match = true;
        }
      });
      if (!match) {
        select.value = '1';
      }
    });
  }

  // --- Skip and play -------------------------------------------------------

  function skip(audio, seconds) {
    if (!audio || !(audio.readyState >= 1)) {
      return; // no metadata yet: nothing to seek in
    }
    var duration = isFinite(audio.duration) ? audio.duration : Infinity;
    audio.currentTime = Math.min(Math.max(audio.currentTime + seconds, 0), duration);
  }

  function playingAudio() {
    var found = null;
    each(allAudio(), function (audio) {
      if (!audio.paused && !found) {
        found = audio;
      }
    });
    return found;
  }

  var lastAudio = null;

  function setPlayLabel(audio) {
    var controls = controlsFor(audio);
    var button = controls && controls.querySelector('[data-action="toggle-play"]');
    if (button) {
      button.setAttribute('aria-label', audio.paused ? 'Play' : 'Pause');
      button.innerHTML = audio.paused ? '&#9654;' : '&#10074;&#10074;';
    }
  }

  // --- Sleep timer ---------------------------------------------------------

  var sleep = null; // {remaining: ms, end: bool, lastTick: ms}
  var ticker = null;

  function format(ms) {
    var total = Math.max(0, Math.ceil(ms / 1000));
    var minutes = Math.floor(total / 60);
    var seconds = total % 60;
    return minutes + ':' + (seconds < 10 ? '0' : '') + seconds;
  }

  function showSleep() {
    each(document.querySelectorAll('[data-sleep-status]'), function (status) {
      status.hidden = !sleep;
      var text = status.querySelector('[data-sleep-text]');
      if (sleep && text) {
        text.textContent = sleep.end
          ? ((window.tsT && tsT('sleep_end')) || 'Sleep at the end of this recording')
          : ((window.tsT && tsT('sleep_in', {time: format(sleep.remaining)})) ||
             ('Sleep in ' + format(sleep.remaining)));
      }
    });
    if (!sleep) {
      each(document.querySelectorAll('[data-action="sleep-timer"]'), function (select) {
        select.value = '';
      });
    }
  }

  function fadeAndPause() {
    var audio = playingAudio();
    cancelSleep();
    if (!audio) {
      return;
    }
    var start = audio.volume;
    var began = Date.now();
    var fade = window.setInterval(function () {
      var share = Math.min((Date.now() - began) / FADE_MS, 1);
      audio.volume = start * (1 - share);
      if (share >= 1) {
        window.clearInterval(fade);
        each(allAudio(), function (other) {
          other.pause();
        });
        audio.volume = start;
      }
    }, 100);
  }

  function tick() {
    if (!sleep || sleep.end) {
      return;
    }
    var now = Date.now();
    // Only time spent playing counts down
    if (playingAudio()) {
      sleep.remaining -= now - sleep.lastTick;
    }
    sleep.lastTick = now;
    if (sleep.remaining <= 0) {
      fadeAndPause();
    } else {
      showSleep();
    }
  }

  function startSleep(value) {
    cancelSleep();
    if (!value) {
      return;
    }
    if (value === 'end') {
      sleep = {end: true, remaining: 0, lastTick: Date.now()};
    } else {
      sleep = {end: false, remaining: parseFloat(value) * 60000, lastTick: Date.now()};
      ticker = window.setInterval(tick, 500);
    }
    each(document.querySelectorAll('[data-action="sleep-timer"]'), function (select) {
      select.value = value;
    });
    showSleep();
  }

  function cancelSleep() {
    sleep = null;
    if (ticker) {
      window.clearInterval(ticker);
      ticker = null;
    }
    showSleep();
  }

  // --- Media Session -------------------------------------------------------

  function cardText(audio, selector) {
    var card = audio.closest('.card, .listen-rail, li, section');
    var node = card && card.querySelector(selector);
    return node ? node.textContent.replace(/\s+/g, ' ').trim() : '';
  }

  function updateMediaSession(audio) {
    if (!('mediaSession' in navigator)) {
      return;
    }
    try {
      if (window.MediaMetadata) {
        navigator.mediaSession.metadata = new window.MediaMetadata({
          title: cardText(audio, 'h4, h3, .card-title') || document.title,
          artist: cardText(audio, 'h5, .teacher') || 'Tanach Study',
          album: 'Tanach Study',
        });
      }
      navigator.mediaSession.setActionHandler('seekbackward', function () {
        skip(lastAudio, -SKIP);
      });
      navigator.mediaSession.setActionHandler('seekforward', function () {
        skip(lastAudio, SKIP);
      });
    } catch (e) {
      // An older browser without one of the actions
    }
  }

  // --- Wiring --------------------------------------------------------------

  document.addEventListener('click', function (event) {
    var el = event.target.closest('[data-action]');
    if (!el) {
      return;
    }
    var action = el.getAttribute('data-action');
    if (action === 'skip') {
      skip(audioFor(el), parseFloat(el.getAttribute('data-seconds')));
    } else if (action === 'toggle-play') {
      var audio = audioFor(el);
      if (audio) {
        if (audio.paused) {
          audio.play();
        } else {
          audio.pause();
        }
      }
    } else if (action === 'sleep-cancel') {
      cancelSleep();
    }
  });

  document.addEventListener('change', function (event) {
    var el = event.target;
    if (!el.matches) {
      return;
    }
    if (el.matches('[data-action="change-speed"]')) {
      var speed = parseFloat(el.value);
      storeSpeed(speed);
      applySpeed(speed);
    } else if (el.matches('[data-action="sleep-timer"]')) {
      startSleep(el.value);
    }
  });

  // Media events do not bubble; listen in the capture phase for every <audio>
  document.addEventListener('play', function (event) {
    var audio = event.target;
    if (!audio || audio.tagName !== 'AUDIO') {
      return;
    }
    audio.playbackRate = storedSpeed();
    lastAudio = audio;
    if (sleep) {
      sleep.lastTick = Date.now();
    }
    setPlayLabel(audio);
    updateMediaSession(audio);
  }, true);

  document.addEventListener('pause', function (event) {
    if (event.target && event.target.tagName === 'AUDIO') {
      setPlayLabel(event.target);
    }
  }, true);

  document.addEventListener('loadedmetadata', function (event) {
    if (event.target && event.target.tagName === 'AUDIO') {
      event.target.playbackRate = storedSpeed();
    }
  }, true);

  document.addEventListener('ended', function (event) {
    if (event.target && event.target.tagName === 'AUDIO') {
      setPlayLabel(event.target);
      if (sleep && sleep.end) {
        // Tells the continuous reading (continuous.js) not to start the next perek
        event.target.setAttribute('data-slept-at-end', '1');
        cancelSleep();
        each(allAudio(), function (other) {
          other.pause();
        });
      }
    }
  }, true);

  document.addEventListener('DOMContentLoaded', function () {
    if (/[?&]sleeptest=1\b/.test(window.location.search)) {
      each(document.querySelectorAll('[data-action="sleep-timer"]'), function (select) {
        var option = document.createElement('option');
        option.value = String(10 / 60);
        option.textContent = '10 seconds (test)';
        select.appendChild(option);
      });
    }
    applySpeed(storedSpeed());
    startAt();
  });

  // ?t=740&r=<recording id> (an Ask "Listen" link, a shared class clip): cue
  // that recording at that second and bring it into view. Nothing plays until
  // the learner presses play (browsers block autoplay anyway).
  function startAt() {
    var params = new URLSearchParams(window.location.search);
    var seconds = parseInt(params.get('t') || '', 10);
    if (!(seconds > 0)) { return; }
    var id = (params.get('r') || '').replace(/[^0-9]/g, '');
    var audio = (id && document.querySelector('audio[data-recording-id="' + id + '"]')) ||
      document.querySelector('audio[data-recording-id]');
    if (!audio) { return; }
    var cue = function () { audio.currentTime = seconds; };
    audio.setAttribute('preload', 'metadata');
    if (audio.readyState >= 1) { cue(); } else { audio.addEventListener('loadedmetadata', cue, { once: true }); audio.load(); }
    var item = audio.closest('li, .listen-item, section') || audio;
    item.classList.add('is-picked');
    if (item.scrollIntoView) { item.scrollIntoView({ block: 'center' }); }
  }
})();
