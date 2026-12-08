/*
 * The live transcript player (spec 48). Every <audio data-transcript> (a recording
 * with a published transcript) gets a "Transcript" button. Opening it fetches
 * /transcripts/<id>.json once, draws every line (all in the DOM, so Ctrl-F
 * works), highlights the line being said and keeps it in view. Scrolling by hand
 * pauses the auto-scroll for 5 s and shows "Back to now". A tap (or Enter) on a
 * line plays from there; the live region speaks only then, never every line.
 * Lines take their direction from their language: Hebrew rtl, English ltr,
 * mixed auto; the time is always ltr at the line's start.
 */
(function () {
  'use strict';

  var panel = document.querySelector('[data-transcript-panel]');
  if (!panel) {
    return;
  }
  var list = panel.querySelector('[data-transcript-lines]');
  var nowButton = panel.querySelector('[data-transcript-now]');
  var live = panel.querySelector('[data-transcript-live]');
  var full = panel.querySelector('[data-transcript-full]');
  var DIRS = { he: 'rtl', en: 'ltr', mixed: 'auto' };
  var PAUSE_MS = 5000;
  var cache = {};
  var audio = null;
  var starts = [];
  var rows = [];
  var current = -1;
  var manualUntil = 0;
  var programmatic = false;
  // A moment link's time, shown until the audio has really moved there
  var pendingMs = 0;

  function clock(ms) {
    var s = Math.floor(ms / 1000);
    var h = Math.floor(s / 3600);
    var m = Math.floor((s % 3600) / 60);
    var sec = s % 60;
    var mm = h ? (m < 10 ? '0' : '') + m : String(m);
    return (h ? h + ':' : '') + mm + ':' + (sec < 10 ? '0' : '') + sec;
  }

  // The last line that starts at or before t (binary search)
  function lineAt(ms) {
    var lo = 0;
    var hi = starts.length - 1;
    var found = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (starts[mid] <= ms) {
        found = mid;
        lo = mid + 1;
      } else {
        hi = mid - 1;
      }
    }
    return found;
  }

  function scrollTo(row) {
    programmatic = true;
    var top = row.offsetTop - list.clientHeight / 3;
    list.scrollTo({ top: top < 0 ? 0 : top, behavior: 'smooth' });
    window.setTimeout(function () { programmatic = false; }, 600);
  }

  function highlight() {
    if (!audio || !starts.length) {
      return;
    }
    var ms = audio.currentTime * 1000;
    if (pendingMs && ms < 1) {
      ms = pendingMs;
    } else {
      pendingMs = 0;
    }
    var i = lineAt(ms);
    if (i === current) {
      return;
    }
    if (current >= 0 && rows[current]) {
      rows[current].classList.remove('is-now');
      rows[current].removeAttribute('aria-current');
    }
    current = i;
    if (i < 0) {
      return;
    }
    rows[i].classList.add('is-now');
    rows[i].setAttribute('aria-current', 'true');
    if (Date.now() >= manualUntil) {
      nowButton.hidden = true;
      scrollTo(rows[i]);
    }
  }

  function render(data) {
    list.textContent = '';
    starts = [];
    rows = [];
    current = -1;
    data.lines.forEach(function (line, i) {
      var li = document.createElement('li');
      li.className = 'transcript-line';
      li.tabIndex = 0;
      li.setAttribute('data-start', line[0]);
      var time = document.createElement('span');
      time.className = 'transcript-time';
      time.dir = 'ltr';
      time.textContent = clock(line[0]);
      var text = document.createElement('span');
      text.className = 'transcript-text';
      text.dir = DIRS[line[3]] || 'auto';
      if (line[3] === 'he') {
        text.lang = 'he';
      }
      text.textContent = line[2];
      li.dir = text.dir === 'rtl' ? 'rtl' : 'ltr';
      li.appendChild(time);
      li.appendChild(document.createTextNode(' '));
      li.appendChild(text);
      list.appendChild(li);
      starts.push(line[0]);
      rows.push(li);
      li.addEventListener('click', function () { jump(i); });
      li.addEventListener('keydown', function (event) {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          jump(i);
        }
      });
    });
    linkCitations();
    highlight();
  }

  // Sefaria's linker, when the page has it (SEFARIA_LINKER_ENABLED): only this list
  function linkCitations() {
    if (window.sefaria && typeof window.sefaria.link === 'function') {
      try {
        window.sefaria.link({ mode: 'popup-click', contentLang: 'bilingual', interfaceLang: 'english', whitelistSelector: '[data-transcript-lines]' });
      } catch (e) {
        // The lines stay plain text
      }
    }
  }

  function jump(i) {
    if (!audio) {
      return;
    }
    audio.currentTime = starts[i] / 1000;
    var playing = audio.play();
    if (playing && playing.catch) {
      playing.catch(function () {});
    }
    manualUntil = 0;
    live.textContent = panel.getAttribute('data-t-jumped') + ' ' + clock(starts[i]);
    highlight();
  }

  function message(text) {
    list.textContent = '';
    var li = document.createElement('li');
    li.className = 'transcript-message';
    li.textContent = text;
    list.appendChild(li);
  }

  function open(player) {
    var id = player.getAttribute('data-recording-id');
    if (audio && audio !== player) {
      audio.removeEventListener('timeupdate', highlight);
      audio.removeEventListener('seeked', highlight);
    }
    audio = player;
    audio.addEventListener('timeupdate', highlight);
    audio.addEventListener('seeked', highlight);
    panel.hidden = false;
    document.body.classList.add('has-transcript');
    if (cache[id]) {
      render(cache[id]);
      return;
    }
    message(panel.getAttribute('data-t-loading'));
    fetch('/transcripts/' + encodeURIComponent(id) + '.json', { credentials: 'omit' })
      .then(function (response) {
        if (!response.ok) {
          throw new Error(String(response.status));
        }
        return response.json();
      })
      .then(function (data) {
        cache[id] = data;
        if (audio === player) {
          render(data);
        }
      })
      .catch(function () {
        message(panel.getAttribute('data-t-error'));
      });
  }

  function close() {
    panel.hidden = true;
    panel.classList.remove('is-full');
    full.setAttribute('aria-pressed', 'false');
    document.body.classList.remove('has-transcript');
  }

  list.addEventListener('scroll', function () {
    if (programmatic) {
      return;
    }
    manualUntil = Date.now() + PAUSE_MS;
    nowButton.hidden = false;
  }, { passive: true });

  nowButton.addEventListener('click', function () {
    manualUntil = 0;
    nowButton.hidden = true;
    if (current >= 0) {
      scrollTo(rows[current]);
    }
  });
  panel.querySelector('[data-transcript-close]').addEventListener('click', close);
  full.addEventListener('click', function () {
    var on = panel.classList.toggle('is-full');
    full.setAttribute('aria-pressed', on ? 'true' : 'false');
  });
  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && !panel.hidden) {
      close();
    }
  });

  Array.prototype.forEach.call(document.querySelectorAll('audio[data-transcript][data-recording-id]'), function (player) {
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'transcript-open btn-flat';
    button.setAttribute('aria-controls', 'transcript-panel');
    button.textContent = panel.getAttribute('data-t-open');
    button.addEventListener('click', function () { open(player); });
    player.insertAdjacentElement('afterend', button);
    // Playing a recording while the panel shows another one follows the new one
    player.addEventListener('play', function () {
      if (!panel.hidden && audio !== player) {
        open(player);
      }
    });
  });

  // A link to a moment ("#t=754&r=45", from Ask or search inside the classes;
  // seek.js cues the audio): open that recording's transcript at that line.
  function openMoment(recording, seconds) {
    var id = String(recording || '').replace(/[^0-9]/g, '');
    var player = id && document.querySelector('audio[data-transcript][data-recording-id="' + id + '"]');
    if (player) {
      var t = parseFloat(seconds);
      pendingMs = isFinite(t) && t > 0 ? t * 1000 : 0;
      open(player);
    }
  }
  document.addEventListener('ts:seek', function (event) {
    var detail = event.detail || {};
    openMoment(detail.recording, detail.seconds);
  });
  var hash = window.location.hash || '';
  var wanted = /(?:^#|&)r=(\d{1,12})(?:&|$)/.exec(hash);
  var at = /(?:^#|&)t=([0-9.]+)(?:&|$)/.exec(hash);
  if (wanted && at) {
    openMoment(wanted[1], at[1]);
  }
})();
