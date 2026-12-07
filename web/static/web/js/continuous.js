/*
 * The continuous טעמים reading (/tanach-study/teamim/).
 *
 * The page lists every stop in order as JSON (#teamim-sequence): a perek, or a
 * part of a parasha, with its readings (Sephardic reader first) or none. This
 * script plays them one after another:
 *   - on `ended` it starts the next stop; a stop with no recording shows a gap
 *     card ("No טעמים recording for Yirmiyahu 8 yet") and skips ahead after
 *     5 seconds, or shows the text of the perek and waits;
 *   - it keeps the place (reading and second) every 15 seconds and when paused or
 *     closed, in localStorage and, when signed in, at /accounts/teamim/state/
 *     (the signed-in place wins when both exist);
 *   - Media Session next/previous move by perek, and the next perek's audio is
 *     fetched when 30 seconds of this one remain.
 * Speed, skip and the sleep timer are player.js; "stop at the end of this
 * sefer" is here.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-continuous]');
  var node = document.getElementById('teamim-sequence');
  if (!root || !node) {
    return;
  }
  var stops = JSON.parse(node.textContent);
  var scope = root.getAttribute('data-scope') || 'all';
  var audio = root.querySelector('[data-audio]');
  if (!audio || !stops.length) {
    return;
  }

  var SAVE_EVERY_MS = 15000;
  var GAP_SECONDS = 5;
  var PRELOAD_AT = 30;
  var LOCAL_KEY = 'ts.teamim';
  var api = window.tsPrivate;

  var els = {
    hebrew: root.querySelector('[data-now-hebrew]'),
    english: root.querySelector('[data-now-english]'),
    reader: root.querySelector('[data-reader-line]'),
    gap: root.querySelector('[data-gap]'),
    gapTitle: root.querySelector('[data-gap-title]'),
    gapNote: root.querySelector('[data-gap-note]'),
    gapText: root.querySelector('[data-gap-text]'),
    readerField: root.querySelector('[data-reader-field]'),
    readerSelect: root.querySelector('[data-reader-select]'),
    stopAtEnd: root.querySelector('[data-stop-at-end]'),
    list: root.querySelector('[data-stop-list]'),
    resume: root.querySelector('[data-resume]'),
    resumeText: root.querySelector('[data-resume-text]')
  };

  var index = 0;
  var readerIndex = 0;
  var gapTimer = null;
  var saveTimer = null;
  var preloaded = null;
  var wantPlay = false;

  function clock(seconds) {
    seconds = Math.max(0, Math.floor(seconds));
    var m = Math.floor(seconds / 60);
    var s = String(seconds % 60).padStart(2, '0');
    return m + ':' + s;
  }

  function find(predicate) {
    for (var i = 0; i < stops.length; i++) {
      if (predicate(stops[i])) {
        return i;
      }
    }
    return -1;
  }

  // --- Place ---------------------------------------------------------------

  function currentReading() {
    var stop = stops[index];
    return stop && stop.r.length ? stop.r[Math.min(readerIndex, stop.r.length - 1)] : null;
  }

  function place() {
    var reading = currentReading();
    return {
      reading: reading ? reading.i : null,
      position: reading ? Math.floor(audio.currentTime || 0) : 0,
      scope: scope
    };
  }

  function saveLocal(state) {
    try {
      window.localStorage.setItem(LOCAL_KEY, JSON.stringify(state));
    } catch (e) {
      // Storage off: the place lasts this visit only
    }
  }

  function readLocal() {
    try {
      return JSON.parse(window.localStorage.getItem(LOCAL_KEY) || 'null');
    } catch (e) {
      return null;
    }
  }

  function save(leaving) {
    var state = place();
    if (state.reading === null) {
      return;
    }
    saveLocal(state);
    if (api) {
      api.post('/accounts/teamim/state/', state, { keepalive: Boolean(leaving) });
    }
  }

  // --- Showing the stop ----------------------------------------------------

  function show() {
    var stop = stops[index];
    els.hebrew.textContent = stop.h;
    els.english.textContent = stop.l;
    var reading = currentReading();
    els.reader.textContent = reading ? 'Read by ' + reading.n : '';
    els.readerField.hidden = stop.r.length < 2;
    if (stop.r.length > 1) {
      els.readerSelect.innerHTML = '';
      stop.r.forEach(function (r, i) {
        var option = document.createElement('option');
        option.value = String(i);
        option.textContent = r.n;
        option.selected = i === readerIndex;
        els.readerSelect.appendChild(option);
      });
    }
    markCurrent();
    updateSession();
  }

  function markCurrent() {
    if (!els.list || !els.list.children.length) {
      return;
    }
    Array.prototype.forEach.call(els.list.children, function (li, i) {
      li.classList.toggle('is-current', i === index);
      if (i === index) {
        li.setAttribute('aria-current', 'true');
      } else {
        li.removeAttribute('aria-current');
      }
    });
  }

  function buildList() {
    stops.forEach(function (stop, i) {
      var li = document.createElement('li');
      if (!stop.r.length) {
        li.className = 'is-gap';
      }
      var button = document.createElement('button');
      button.type = 'button';
      button.textContent = stop.l + (stop.r.length ? '' : ' (no recording yet)');
      button.addEventListener('click', function () {
        go(i, 0, true);
      });
      li.appendChild(button);
      els.list.appendChild(li);
    });
  }

  function hideGap() {
    window.clearInterval(gapTimer);
    gapTimer = null;
    els.gap.hidden = true;
    els.gapText.hidden = true;
    els.gapText.textContent = '';
  }

  // --- Moving --------------------------------------------------------------

  function go(i, offset, play) {
    if (i < 0 || i >= stops.length) {
      return;
    }
    hideGap();
    index = i;
    readerIndex = 0;
    wantPlay = Boolean(play);
    show();
    var reading = currentReading();
    if (!reading) {
      audio.pause();
      audio.removeAttribute('src');
      audio.load();
      showGap(wantPlay);
      return;
    }
    start(reading, offset);
  }

  function start(reading, offset) {
    audio.src = reading.a;
    var seek = function () {
      audio.removeEventListener('loadedmetadata', seek);
      if (offset > 0 && offset < audio.duration) {
        audio.currentTime = offset;
      }
    };
    audio.addEventListener('loadedmetadata', seek);
    if (wantPlay) {
      var promise = audio.play();
      if (promise && promise.catch) {
        promise.catch(function () { /* the browser wants a tap first */ });
      }
    }
  }

  function next() {
    go(index + 1, 0, true);
  }

  function nextIsAnotherSefer() {
    return index + 1 < stops.length && stops[index + 1].s !== stops[index].s;
  }

  function showGap(auto) {
    var stop = stops[index];
    els.gap.hidden = false;
    els.gapTitle.innerHTML = '';
    els.gapTitle.appendChild(document.createTextNode('No '));
    var he = document.createElement('bdi');
    he.lang = 'he';
    he.textContent = 'טעמים';
    els.gapTitle.appendChild(he);
    els.gapTitle.appendChild(document.createTextNode(' recording for ' + stop.l + ' yet'));
    if (!auto || index + 1 >= stops.length) {
      els.gapNote.textContent = index + 1 >= stops.length ? 'That is the end of this reading.' : '';
      return;
    }
    var left = GAP_SECONDS;
    var tell = function () {
      els.gapNote.textContent = 'Skipping ahead in ' + left + ' second' + (left === 1 ? '' : 's') + '.';
    };
    tell();
    gapTimer = window.setInterval(function () {
      left -= 1;
      if (left <= 0) {
        window.clearInterval(gapTimer);
        gapTimer = null;
        skipGap();
      } else {
        tell();
      }
    }, 1000);
  }

  function skipGap() {
    if (els.stopAtEnd.checked && nextIsAnotherSefer()) {
      els.gapNote.textContent = '';
      return;
    }
    next();
  }

  function readText() {
    window.clearInterval(gapTimer);
    gapTimer = null;
    var stop = stops[index];
    var parts = stop.k.split('/');
    var sefer = parts[0];
    var number = parts.length === 2 ? parts[1] : '';
    els.gapNote.textContent = 'Reading the text. Press Skip ahead when you are ready.';
    if (!number) {
      els.gapNote.textContent = 'The text is on the page of this part.';
      return;
    }
    fetch('/tanach-study/teamim/text/' + encodeURIComponent(sefer) + '/' + encodeURIComponent(number) + '/')
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) {
        if (!data) {
          return;
        }
        els.gapText.innerHTML = '';
        data.verses.forEach(function (verse) {
          var p = document.createElement('span');
          p.textContent = verse.t + ' ';
          var n = document.createElement('span');
          n.className = 'verse-number';
          n.textContent = '(' + verse.h + ')';
          els.gapText.appendChild(p);
          els.gapText.appendChild(n);
          els.gapText.appendChild(document.createTextNode(' '));
        });
        els.gapText.hidden = false;
      });
  }

  // --- Audio ---------------------------------------------------------------

  audio.addEventListener('ended', function () {
    save(false);
    if (audio.getAttribute('data-slept-at-end')) {
      // The sleep timer said "end of this recording"
      audio.removeAttribute('data-slept-at-end');
      return;
    }
    if (els.stopAtEnd.checked && nextIsAnotherSefer()) {
      return;
    }
    next();
  });

  audio.addEventListener('play', function () {
    if (!saveTimer) {
      saveTimer = window.setInterval(function () { save(false); }, SAVE_EVERY_MS);
    }
  });

  audio.addEventListener('pause', function () {
    window.clearInterval(saveTimer);
    saveTimer = null;
    if (!audio.ended) {
      save(false);
    }
  });

  audio.addEventListener('timeupdate', function () {
    if (!audio.duration || audio.duration - audio.currentTime > PRELOAD_AT) {
      return;
    }
    var following = stops[index + 1];
    if (following && following.r.length && preloaded !== following.r[0].a) {
      preloaded = following.r[0].a;
      var warm = new Audio();
      warm.preload = 'auto';
      warm.src = preloaded;
    }
  });

  window.addEventListener('pagehide', function () { save(true); });

  els.readerSelect.addEventListener('change', function () {
    var offset = audio.currentTime || 0;
    readerIndex = parseInt(els.readerSelect.value, 10) || 0;
    wantPlay = !audio.paused;
    show();
    start(currentReading(), offset);
  });

  root.querySelector('[data-action-next]').addEventListener('click', function () {
    go(index + 1, 0, !audio.paused);
  });
  root.querySelector('[data-action-previous]').addEventListener('click', function () {
    go(index - 1, 0, !audio.paused);
  });
  root.querySelector('[data-action-skip]').addEventListener('click', function () {
    next();
  });
  root.querySelector('[data-action-text]').addEventListener('click', readText);

  // --- Media Session -------------------------------------------------------

  function updateSession() {
    if (!('mediaSession' in navigator) || !window.MediaMetadata) {
      return;
    }
    var stop = stops[index];
    var reading = currentReading();
    try {
      navigator.mediaSession.metadata = new window.MediaMetadata({
        title: stop.h + ' · ' + stop.l,
        artist: reading ? reading.n : 'Tanach Study',
        album: 'Continuous טעמים reading'
      });
      navigator.mediaSession.setActionHandler('nexttrack', function () { go(index + 1, 0, true); });
      navigator.mediaSession.setActionHandler('previoustrack', function () { go(index - 1, 0, true); });
    } catch (e) {
      // An older browser without these actions
    }
  }

  // --- Start and resume ----------------------------------------------------

  function offerResume(state) {
    var i = find(function (s) {
      return s.r.some(function (r) { return r.i === state.reading; });
    });
    if (i < 0) {
      return;
    }
    var stop = stops[i];
    els.resumeText.textContent = 'Continue at ' + stop.l + ' · ' + clock(state.position);
    els.resume.hidden = false;
    root.querySelector('[data-action-resume]').onclick = function () {
      els.resume.hidden = true;
      var r = stops[i].r.findIndex(function (x) { return x.i === state.reading; });
      go(i, state.position, true);
      if (r > 0) {
        readerIndex = r;
        show();
        start(currentReading(), state.position);
      }
    };
    root.querySelector('[data-action-restart]').onclick = function () {
      els.resume.hidden = true;
      go(0, 0, true);
    };
  }

  function begin() {
    var wanted = root.getAttribute('data-start');
    var i = wanted ? find(function (s) { return s.k === wanted; }) : -1;
    if (i >= 0) {
      go(i, 0, false);
      return;
    }
    go(find(function (s) { return s.r.length; }), 0, false);
    var local = readLocal();
    var asked = api ? api.get('/accounts/teamim/state/') : Promise.resolve(null);
    asked.then(function (reply) {
      var state = reply && reply.state ? reply.state : local;
      if (state && state.reading && state.scope === scope) {
        offerResume(state);
      }
    });
  }

  buildList();
  begin();
})();
