/*
 * The player dock. Every recording on a page plays in one <audio> that lives in
 * the dock (templates/web/partials/dock.html), which every page renders.
 *
 * - A page's own player is never shown. Each <audio> stays in the page (it holds
 *   the recording's address and is the player when there is no script) but is
 *   replaced by a play button with the recording's length. Pressing it starts the
 *   recording in the dock. While that recording is playing the button is disabled
 *   and looks flat and muted; pausing is done in the dock only.
 * - Navigations are normal page loads. What the dock holds is kept as one record in
 *   localStorage (dock-store.js, key "ts.dock") and each page's dock restores it:
 *   it shows the same recording at the same place and, if it was playing in this
 *   tab, carries on. If the browser refuses to start sound without a press, the dock
 *   is simply ready to resume: nothing ever starts on its own against the browser.
 * - Another tab that starts playing takes over: the record is shared, so this tab
 *   pauses and shows what the other tab is playing (last writer wins).
 * - When a recording ends, the next part of the page plays, or the next perek (the
 *   page's rel="next" link) is opened and its first recording plays; otherwise the
 *   record is cleared.
 *
 * - Speed and a sleep timer live in the dock too (dock-prefs.js): the speed is kept
 *   in its own localStorage key, the timer in sessionStorage so it carries on across
 *   the page loads of one visit. The timer only ever stops playback.
 *
 * Nothing is sent to the server.
 */
(function () {
  'use strict';

  var SKIP = 15;
  var SAVE_EVERY_MS = 2000; // how often a playing position is written
  var FRESH_MS = 20000; // a record newer than this, playing in this tab, is a navigation

  var dock = document.querySelector('[data-dock]');
  var audio = dock && dock.querySelector('[data-dock-audio]');
  var store = window.tsDockStore;
  var prefs = window.tsDockPrefs;
  if (!dock || !audio || !store || !prefs) {
    document.documentElement.classList.remove('ts-dock-on'); // keep the native players
    return;
  }

  var els = {
    link: dock.querySelector('[data-dock-link]'),
    teacher: dock.querySelector('[data-dock-teacher]'),
    toggle: dock.querySelector('[data-dock-action="toggle"]'),
    seek: dock.querySelector('[data-dock-seek]'),
    elapsed: dock.querySelector('[data-dock-elapsed]'),
    total: dock.querySelector('[data-dock-total]'),
    status: dock.querySelector('[data-dock-status]'),
    speed: dock.querySelector('[data-dock-speed]'),
    sleep: dock.querySelector('[data-dock-sleep]'),
    sleepLeft: dock.querySelector('[data-dock-sleep-left]')
  };

  // Reading area('localStorage') itself can throw when storage is blocked
  function area(name) {
    try {
      return window[name];
    } catch (e) {
      return null;
    }
  }

  var tab = store.tabId(area('sessionStorage'));
  // What the dock holds: {src, title, teacher, recording, pageUrl, nextUrl}
  var current = null;
  var isOwner = false; // this tab wrote the record last, so it may write it again
  var pendingTime = 0;
  var seeking = false;
  var lastSave = 0;
  var advancing = false; // the next perek is being opened: the record is already written

  function each(list, callback) {
    Array.prototype.forEach.call(list, callback);
  }

  function pageAudios() {
    return document.querySelectorAll('main audio');
  }

  function here() {
    return window.location.pathname + window.location.search;
  }

  // A class recording (not a reading): the ones that move on when they end
  function isClass(a) {
    return a.hasAttribute('data-title') && !a.hasAttribute('data-kind');
  }

  function nextLink() {
    var a = document.querySelector('main a[rel~="next"]');
    if (!a) {
      return '';
    }
    try {
      var url = new URL(a.getAttribute('href'), window.location.href);
      return url.origin === window.location.origin ? url.pathname + url.search : '';
    } catch (e) {
      return '';
    }
  }

  function track(a) {
    return {
      src: a.getAttribute('src'),
      title: a.getAttribute('data-title') || document.title,
      teacher: a.getAttribute('data-teacher') || '',
      recording: a.getAttribute('data-recording') || '',
      pageUrl: here(),
      nextUrl: isClass(a) ? nextLink() : ''
    };
  }

  // The class recordings of this page in order (the parts of a perek)
  function recordings() {
    var list = [];
    each(pageAudios(), function (a) {
      if (isClass(a) && a.getAttribute('src')) {
        list.push(track(a));
      }
    });
    return list;
  }

  function format(seconds) {
    var total = isFinite(seconds) ? Math.max(0, Math.floor(seconds)) : 0;
    var s = total % 60;
    return Math.floor(total / 60) + ':' + (s < 10 ? '0' : '') + s;
  }

  // --- The dock itself -------------------------------------------------------

  function show(visible) {
    dock.hidden = !visible;
    document.body.classList.toggle('has-dock', visible);
  }

  function render() {
    if (!current) {
      show(false);
      syncCards();
      return;
    }
    els.link.textContent = current.title;
    els.link.setAttribute('href', current.pageUrl || '#');
    els.teacher.textContent = current.teacher;
    show(true);
    renderPlay();
    renderTime();
  }

  function renderPlay() {
    els.toggle.setAttribute('aria-label', audio.paused ? 'Play' : 'Pause');
    els.toggle.innerHTML = audio.paused ? '&#9654;' : '&#10074;&#10074;';
    syncCards();
  }

  function renderTime() {
    var duration = isFinite(audio.duration) ? audio.duration : 0;
    els.seek.max = String(Math.floor(duration));
    if (!seeking) {
      els.seek.value = String(Math.floor(audio.currentTime || pendingTime));
    }
    els.elapsed.textContent = format(audio.currentTime || pendingTime);
    els.total.textContent = format(duration);
  }

  // Put a recording in the dock, paused, at `time`
  function load(item, time) {
    current = {
      src: item.src,
      title: item.title,
      teacher: item.teacher,
      recording: item.recording || '',
      pageUrl: item.pageUrl || '',
      nextUrl: item.nextUrl || ''
    };
    pendingTime = time || 0;
    audio.setAttribute('data-recording', current.recording);
    audio.preload = 'none'; // pressing play loads it; restoring never fetches the audio
    audio.src = item.src;
    if (pendingTime) {
      try {
        audio.currentTime = pendingTime; // where playback will start
      } catch (e) {
        // Applied when the metadata arrives
      }
    }
    render();
  }

  function play() {
    var started = audio.play();
    if (started && started.catch) {
      started.catch(function () {
        renderPlay(); // refused: stays paused, ready to resume
        save();
      });
    }
  }

  // --- Speed and the sleep timer -----------------------------------------------

  var sleepTimer = null; // {end: true} or {until: ms}
  var sleepTick = null;

  // A new recording starts again at the default speed unless the default is set too
  function applySpeed(speed) {
    audio.defaultPlaybackRate = speed;
    audio.playbackRate = speed;
    els.speed.value = String(speed);
  }

  function renderSleep() {
    if (!sleepTimer) {
      els.sleep.value = '0';
    } else if (sleepTimer.end) {
      els.sleep.value = 'end';
    } else if (els.sleep.value === '0' || els.sleep.value === 'end') {
      els.sleep.value = 'running'; // a timer restored on a new page: the time left is shown beside it
    }
    if (!sleepTimer || sleepTimer.end) {
      els.sleepLeft.textContent = sleepTimer ? 'at the end' : '';
      return;
    }
    var left = Math.max(0, Math.ceil((sleepTimer.until - Date.now()) / 1000));
    els.sleepLeft.textContent = format(left) + ' left';
  }

  function stopSleep() {
    window.clearInterval(sleepTick);
    sleepTick = null;
    sleepTimer = null;
    prefs.clearSleep(area('sessionStorage'));
    renderSleep();
  }

  // The timer ran out: pause, and say so. It never starts anything.
  function sleepEnded() {
    stopSleep();
    if (current && !audio.paused) {
      isOwner = true;
      audio.pause();
      save();
    }
    announce('Sleep timer ended. Paused.');
  }

  function tickSleep() {
    if (!sleepTimer || sleepTimer.end) {
      return;
    }
    if (Date.now() >= sleepTimer.until) {
      sleepEnded();
    } else {
      renderSleep();
    }
  }

  function runSleep() {
    window.clearInterval(sleepTick);
    sleepTick = null;
    if (sleepTimer && !sleepTimer.end) {
      sleepTick = window.setInterval(tickSleep, 1000);
    }
    renderSleep();
  }

  function setSleep(value) {
    var minutes = value === 'end' ? 'end' : parseInt(value, 10);
    var timer = value === '0' ? null : prefs.startSleep(area('sessionStorage'), minutes, Date.now());
    if (!timer) {
      stopSleep();
      return;
    }
    sleepTimer = timer;
    runSleep();
    announce(timer.end ? 'Sleep timer: stops at the end of this recording' :
      'Sleep timer: stops in ' + minutes + ' minutes');
  }

  function restorePrefs() {
    applySpeed(prefs.readSpeed(area('localStorage')));
    sleepTimer = prefs.readSleep(area('sessionStorage'), Date.now());
    runSleep();
  }

  // --- The one stored record ---------------------------------------------------

  function save() {
    if (!current || !isOwner || advancing) {
      return;
    }
    lastSave = Date.now();
    store.write(area('localStorage'), {
      src: current.src,
      title: current.title,
      teacher: current.teacher,
      recording: current.recording,
      pageUrl: current.pageUrl,
      nextUrl: current.nextUrl,
      position: audio.currentTime || pendingTime,
      playing: !audio.paused,
      advance: false,
      owner: tab
    }, Date.now());
  }

  function clear() {
    audio.pause();
    audio.removeAttribute('src');
    audio.setAttribute('data-recording', '');
    audio.load();
    current = null;
    pendingTime = 0;
    isOwner = false;
    stopSleep();
    store.clear(area('localStorage'));
    render();
  }

  function announce(text) {
    els.status.textContent = text;
  }

  // --- A page's own players: a play button and the length --------------------

  var lengths = {}; // src -> seconds

  function lengthText(seconds) {
    var total = Math.floor(seconds);
    var h = Math.floor(total / 3600);
    var m = Math.floor((total % 3600) / 60);
    var s = total % 60;
    return (h ? h + ':' + (m < 10 ? '0' : '') + m : m) + ':' + (s < 10 ? '0' : '') + s;
  }

  function showLength(control, seconds) {
    var label = control.querySelector('.ts-play-length');
    label.textContent = seconds > 0 ? lengthText(seconds) : '';
  }

  // The length comes from the recording's own metadata, read without playing or showing anything
  function askLength(a, control) {
    var src = a.getAttribute('src');
    if (lengths[src]) {
      showLength(control, lengths[src]);
      return;
    }
    var probe = new Audio();
    probe.preload = 'metadata';
    probe.addEventListener('loadedmetadata', function () {
      if (isFinite(probe.duration)) {
        lengths[src] = probe.duration;
        showLength(control, probe.duration);
      }
      probe.removeAttribute('src');
    });
    probe.src = src;
  }

  function cardControl(a) {
    var wrap = a.nextElementSibling;
    if (wrap && wrap.classList.contains('ts-play-wrap')) {
      return wrap;
    }
    wrap = document.createElement('span');
    wrap.className = 'ts-play-wrap';
    wrap.innerHTML = '<button type="button" class="ts-play" data-card-action="play">' +
      '<span class="ts-play-icon" aria-hidden="true">&#9654;</span>' +
      '<span class="ts-play-text">Play</span>' +
      '<span class="ts-play-length"></span></button>';
    a.parentNode.insertBefore(wrap, a.nextSibling);
    if (a.getAttribute('src')) {
      askLength(a, wrap);
    } else {
      wrap.querySelector('button').disabled = true; // a recording that is not there yet
    }
    return wrap;
  }

  // The button of a recording that is playing in the dock is disabled and muted
  function syncCards() {
    each(pageAudios(), function (a) {
      var wrap = cardControl(a);
      var button = wrap.querySelector('.ts-play');
      var title = a.getAttribute('data-title') || '';
      var playing = !!current && a.getAttribute('src') === current.src && !audio.paused;
      if (!a.getAttribute('src')) {
        return;
      }
      button.disabled = playing;
      button.classList.toggle('is-playing', playing);
      button.setAttribute('aria-pressed', playing ? 'true' : 'false');
      button.setAttribute('aria-label', (playing ? 'Playing: ' : 'Play ') + title);
      wrap.title = playing ? 'Playing' : '';
      if (current && a.getAttribute('src') === current.src && audio.duration > 0) {
        showLength(wrap, audio.duration);
      }
    });
  }

  // Show the part (tab) a docked recording belongs to
  function revealCard() {
    each(pageAudios(), function (a) {
      if (current && a.getAttribute('src') === current.src) {
        var holder = a.closest('[data-part]');
        var tabButton = holder && holder.hidden && document.querySelector(
          '[data-action="select-part"][data-index="' + holder.getAttribute('data-part') + '"]');
        if (tabButton) {
          tabButton.click();
        }
      }
    });
  }

  // The play button of a page's recording starts it in the dock (resuming it if it is already docked)
  function startFromCard(button) {
    var wrap = button.closest('.ts-play-wrap');
    var a = wrap && wrap.previousElementSibling;
    if (!a || a.tagName !== 'AUDIO') {
      return;
    }
    isOwner = true;
    if (!current || current.src !== a.getAttribute('src')) {
      load(track(a), 0);
    }
    play();
    save();
  }

  // --- Moving on when a recording ends ---------------------------------------

  function ended() {
    if (!current) {
      return;
    }
    if (sleepTimer && sleepTimer.end) {
      // Sleep timer "end of recording": stay here, at the start, paused
      stopSleep();
      isOwner = true;
      try {
        audio.currentTime = 0;
      } catch (e) {
        // Applied when the metadata arrives
      }
      pendingTime = 0;
      renderTime();
      save();
      announce('Sleep timer ended. Paused.');
      return;
    }
    var onItsPage = current.pageUrl === here();
    if (onItsPage) {
      // The next part of this perek, if it has one
      var list = recordings();
      var index = -1;
      list.forEach(function (item, i) {
        if (item.src === current.src) {
          index = i;
        }
      });
      if (index >= 0 && index + 1 < list.length) {
        isOwner = true;
        load(list[index + 1], 0);
        play();
        save();
        announce('Playing ' + current.title);
        revealCard();
        return;
      }
      // Otherwise the next perek: the record says to start it, and its page does
      if (current.nextUrl) {
        isOwner = true;
        advancing = true;
        store.write(area('localStorage'), {
          src: current.src, title: current.title, teacher: current.teacher,
          recording: current.recording, pageUrl: current.pageUrl, nextUrl: current.nextUrl,
          position: 0, playing: false, advance: true, owner: tab
        }, Date.now());
        window.location.assign(current.nextUrl);
        return;
      }
    }
    clear();
  }

  // --- Restoring what the last page was doing --------------------------------

  // The record says to start this page's first recording (the previous one ended)
  function arriveByAdvance() {
    var list = recordings();
    if (!list.length) {
      clear();
      return;
    }
    isOwner = true;
    load(list[0], 0);
    play();
    save();
    announce('Playing ' + current.title);
  }

  function restore() {
    var record = store.read(area('localStorage'), Date.now());
    if (!record) {
      return;
    }
    var mine = record.owner === tab;
    var fresh = Date.now() - record.updatedAt < FRESH_MS;
    if (record.advance) {
      if (mine && fresh) {
        arriveByAdvance();
      } else {
        store.clear(area('localStorage')); // an advance nobody finished
      }
      return;
    }
    isOwner = mine;
    load(record, record.position);
    if (mine && record.playing && fresh) {
      play(); // carries on; if the browser refuses, the dock stays ready to resume
    }
  }

  // Another tab wrote the record: it plays, this tab pauses and shows the same thing
  function followOtherTab() {
    var record = store.read(area('localStorage'), Date.now());
    if (record && record.owner === tab) {
      return;
    }
    isOwner = false;
    audio.pause();
    if (!record) {
      current = null;
      pendingTime = 0;
      audio.removeAttribute('src');
      audio.setAttribute('data-recording', '');
      audio.load();
      render();
      return;
    }
    if (!current || current.src !== record.src) {
      load(record, record.position);
    } else {
      pendingTime = record.position;
      try {
        audio.currentTime = record.position;
      } catch (e) {
        // Applied when the metadata arrives
      }
      renderTime();
    }
  }

  window.addEventListener('storage', function (event) {
    if (event.key === null || event.key === store.KEY) {
      followOtherTab();
    }
  });

  // --- Controls ---------------------------------------------------------------

  document.addEventListener('click', function (event) {
    var card = event.target.closest && event.target.closest('[data-card-action="play"]');
    if (card) {
      startFromCard(card);
    }
  });

  dock.addEventListener('click', function (event) {
    var button = event.target.closest('[data-dock-action]');
    if (!button) {
      return;
    }
    var action = button.getAttribute('data-dock-action');
    if (action === 'close') {
      clear();
      return;
    }
    isOwner = true;
    if (action === 'toggle') {
      if (audio.paused) {
        play();
      } else {
        audio.pause();
      }
    } else if (audio.readyState >= 1) {
      var span = action === 'back' ? -SKIP : SKIP;
      var end = isFinite(audio.duration) ? audio.duration : Infinity;
      audio.currentTime = Math.min(Math.max(audio.currentTime + span, 0), end);
    }
    save();
  });

  els.speed.addEventListener('change', function () {
    var speed = Number(els.speed.value);
    if (prefs.writeSpeed(area('localStorage'), speed)) {
      applySpeed(speed);
    }
  });
  els.sleep.addEventListener('change', function () {
    setSleep(els.sleep.value);
  });

  els.seek.addEventListener('input', function () {
    seeking = true;
    els.elapsed.textContent = format(parseFloat(els.seek.value));
  });
  els.seek.addEventListener('change', function () {
    seeking = false;
    isOwner = true;
    if (audio.readyState >= 1) {
      audio.currentTime = parseFloat(els.seek.value);
    } else {
      pendingTime = parseFloat(els.seek.value);
      try {
        audio.currentTime = pendingTime;
      } catch (e) {
        // Applied when the metadata arrives
      }
    }
    save();
  });

  audio.addEventListener('loadedmetadata', function () {
    if (pendingTime) {
      if (Math.abs(audio.currentTime - pendingTime) > 1) {
        audio.currentTime = pendingTime;
      }
      pendingTime = 0;
    }
    renderTime();
  });
  audio.addEventListener('timeupdate', function () {
    renderTime();
    if (!audio.paused && Date.now() - lastSave >= SAVE_EVERY_MS) {
      save();
    }
  });
  audio.addEventListener('durationchange', renderTime);
  audio.addEventListener('play', function () {
    renderPlay();
    setMediaSession();
  });
  audio.addEventListener('pause', renderPlay);
  audio.addEventListener('ended', function () {
    renderPlay();
    ended();
  });

  // Lock screens and headphones
  function setMediaSession() {
    if (!('mediaSession' in navigator) || !current) {
      return;
    }
    try {
      if (window.MediaMetadata) {
        navigator.mediaSession.metadata = new window.MediaMetadata({
          title: current.title, artist: current.teacher || 'Tanach Study', album: 'Tanach Study'
        });
      }
      navigator.mediaSession.setActionHandler('seekbackward', function () {
        audio.currentTime = Math.max(audio.currentTime - SKIP, 0);
      });
      navigator.mediaSession.setActionHandler('seekforward', function () {
        audio.currentTime = audio.currentTime + SKIP;
      });
      navigator.mediaSession.setActionHandler('nexttrack', function () {
        ended();
      });
    } catch (e) {
      // An older browser without one of the actions
    }
  }

  // Leaving the page: write where this tab is, but only if this tab owns the record,
  // so a tab that is only showing another tab's recording never overwrites it
  window.addEventListener('pagehide', save);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') {
      save();
    }
  });

  restorePrefs();
  restore();
  syncCards();
})();
