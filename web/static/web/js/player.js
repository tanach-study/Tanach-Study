/*
 * Audio player controls: skip 15 seconds, remembered playback speed, sleep
 * timer. Plain JavaScript on top of the <audio> element in each player card;
 * without it the browser's own controls and the speed selector still work.
 */
(function () {
  'use strict';

  var SPEED_KEY = 'tanach-study-speed';

  function store(key, value) {
    try {
      if (value === null) {
        window.localStorage.removeItem(key);
      } else {
        window.localStorage.setItem(key, value);
      }
    } catch (e) {
      /* storage blocked: the setting just is not remembered */
    }
  }

  function load(key) {
    try {
      return window.localStorage.getItem(key);
    } catch (e) {
      return null;
    }
  }

  function audioOf(el) {
    var card = el.closest('.card-content');
    return card && card.querySelector('audio');
  }

  function formatLeft(seconds) {
    var m = Math.floor(seconds / 60);
    var s = Math.floor(seconds % 60);
    return m + ':' + (s < 10 ? '0' : '') + s + ' left';
  }

  // One sleep timer per page: starting it on another recording moves it there.
  var sleep = { audio: null, select: null, label: null, timer: null, endsAt: 0, onEnd: null };

  function clearSleep() {
    window.clearInterval(sleep.timer);
    if (sleep.audio && sleep.onEnd) {
      sleep.audio.removeEventListener('ended', sleep.onEnd);
    }
    if (sleep.label) {
      sleep.label.textContent = '';
    }
    sleep.timer = null;
    sleep.onEnd = null;
  }

  function stopPlayback() {
    if (sleep.audio) {
      sleep.audio.pause();
    }
    if (sleep.select) {
      sleep.select.value = '0';
    }
    clearSleep();
  }

  function startSleep(select) {
    if (sleep.select && sleep.select !== select) {
      sleep.select.value = '0';
    }
    clearSleep();
    sleep.select = select;
    sleep.audio = audioOf(select);
    sleep.label = select.parentNode.querySelector('[data-sleep-left]');
    if (select.value === '0' || !sleep.audio) {
      return;
    }
    if (select.value === 'end') {
      // Playback stops by itself at the end; just reset the selector.
      sleep.onEnd = stopPlayback;
      sleep.audio.addEventListener('ended', sleep.onEnd);
      sleep.label.textContent = 'stops at the end';
      return;
    }
    sleep.endsAt = Date.now() + parseInt(select.value, 10) * 60000;
    var tick = function () {
      var left = Math.round((sleep.endsAt - Date.now()) / 1000);
      if (left <= 0) {
        stopPlayback();
      } else {
        sleep.label.textContent = formatLeft(left);
      }
    };
    tick();
    sleep.timer = window.setInterval(tick, 1000);
  }

  var actions = {
    'skip-audio': function (el) {
      var audio = audioOf(el);
      if (!audio) {
        return;
      }
      var target = audio.currentTime + parseFloat(el.getAttribute('data-seconds'));
      var max = isFinite(audio.duration) ? audio.duration : target;
      audio.currentTime = Math.max(0, Math.min(target, max));
    }
  };

  document.addEventListener('click', function (event) {
    var el = event.target.closest('[data-action]');
    var action = el && actions[el.getAttribute('data-action')];
    if (action) {
      action(el);
    }
  });

  document.addEventListener('change', function (event) {
    var el = event.target;
    if (!el.matches) {
      return;
    }
    if (el.matches('[data-action="sleep-timer"]')) {
      startSleep(el);
    } else if (el.matches('[data-action="change-speed"]')) {
      // site.js sets this audio's speed; remember it and apply it to the others.
      store(SPEED_KEY, el.value);
      applySpeed(el.value);
    }
  });

  function applySpeed(value) {
    var rate = parseFloat(value);
    Array.prototype.forEach.call(document.querySelectorAll('audio'), function (audio) {
      audio.playbackRate = rate;
    });
    Array.prototype.forEach.call(document.querySelectorAll('[data-action="change-speed"]'), function (select) {
      select.value = value;
    });
  }

  document.addEventListener('DOMContentLoaded', function () {
    Array.prototype.forEach.call(document.querySelectorAll('[data-player-js]'), function (node) {
      node.hidden = false;
    });
    var saved = load(SPEED_KEY);
    if (saved && !isNaN(parseFloat(saved))) {
      applySpeed(saved);
    }
  });
})();
