/*
 * The player dock. Every recording on a page plays in one <audio> that lives in
 * the dock (templates/web/partials/dock.html), outside <main>, so it keeps going
 * while a visitor moves between pages.
 *
 * - A page's own player is never shown. Each <audio> stays in the page (it holds
 *   the recording's address and is the player when there is no script) but is
 *   replaced by a play button with the recording's length. Pressing it starts the
 *   recording in the dock. While that recording is playing the button is disabled
 *   and looks pressed in; pausing is done in the dock only.
 * - While something is docked, a click on a link to another study page is a
 *   "soft" navigation: the page is fetched and only <main> is swapped. Any other
 *   page (the marketing pages, a failed fetch) is a normal page load.
 * - A normal page load stops audio, so the dock is saved in sessionStorage and
 *   comes back paused at the same place. Nothing ever starts without a press.
 * - When a recording the visitor started ends, the next part of the perek, then
 *   the next perek (the page's rel="next" link) plays.
 *
 * Nothing is sent to the server.
 */
(function () {
  'use strict';

  var KEY = 'ts.dock';
  var SKIP = 15;
  var dock = document.querySelector('[data-dock]');
  var audio = dock && dock.querySelector('[data-dock-audio]');
  if (!dock || !audio) {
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
    status: dock.querySelector('[data-dock-status]')
  };

  // What the dock holds: {src, title, teacher, recording, pageUrl, nextUrl, queue: [{src, title, teacher, recording}]}
  var current = null;
  var pendingTime = 0;
  var seeking = false;
  var softUsed = false;
  var shownPath = location.pathname + location.search;
  var navToken = 0;

  function each(list, callback) {
    Array.prototype.forEach.call(list, callback);
  }

  function pageAudios() {
    return document.querySelectorAll('main audio');
  }

  // A class recording (not a reading): the ones that queue and move on
  function isClass(a) {
    return a.hasAttribute('data-title') && !a.hasAttribute('data-kind');
  }

  function relative(href, base) {
    try {
      var url = new URL(href, base || location.href);
      return url.origin === location.origin ? url.pathname + url.search : '';
    } catch (e) {
      return '';
    }
  }

  function nextLink(root, base) {
    var a = root.querySelector('main a[rel~="next"]');
    return a ? relative(a.getAttribute('href'), base) : '';
  }

  function track(a) {
    return {
      src: a.getAttribute('src'),
      title: a.getAttribute('data-title') || document.title,
      teacher: a.getAttribute('data-teacher') || '',
      recording: a.getAttribute('data-recording') || ''
    };
  }

  // The class recordings of a page in order (the parts of a perek)
  function recordingsOf(root) {
    var list = [];
    each(root.querySelectorAll('main audio[data-title][src]'), function (a) {
      if (!a.hasAttribute('data-kind')) {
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

  function load(item, time) {
    current = {
      src: item.src,
      title: item.title,
      teacher: item.teacher,
      recording: item.recording || '',
      pageUrl: item.pageUrl || '',
      nextUrl: item.nextUrl || '',
      queue: item.queue || []
    };
    pendingTime = time || 0;
    audio.setAttribute('data-recording', current.recording);
    audio.src = item.src;
    audio.preload = 'none'; // pressing play loads it; restoring or loading never fetches the audio
    render();
  }

  function play() {
    var started = audio.play();
    if (started && started.catch) {
      started.catch(renderPlay);
    }
  }

  function clear() {
    audio.pause();
    audio.removeAttribute('src');
    audio.setAttribute('data-recording', '');
    audio.load();
    current = null;
    pendingTime = 0;
    try {
      window.sessionStorage.removeItem(KEY);
    } catch (e) {
      // Storage switched off: nothing to forget
    }
    render();
  }

  function announce(text) {
    els.status.textContent = text;
  }

  // --- A page's own players: a play button and the length --------------------

  var lengths = {}; // src -> seconds, so a swap does not ask again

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
    if (!src) {
      return;
    }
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

  // The button of a recording that is playing in the dock is disabled and pressed in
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
        var tab = holder && holder.hidden && document.querySelector(
          '[data-action="select-part"][data-index="' + holder.getAttribute('data-part') + '"]');
        if (tab) {
          tab.click();
        }
      }
    });
  }

  // What to dock for a page recording: it, what follows it on the page, and
  // where the next perek is.
  function describe(a) {
    var info = track(a);
    info.pageUrl = shownPath;
    info.queue = [];
    info.nextUrl = '';
    if (isClass(a)) {
      var all = recordingsOf(document);
      var index = -1;
      all.forEach(function (t, i) {
        if (t.src === info.src) {
          index = i;
        }
      });
      info.queue = index >= 0 ? all.slice(index + 1) : [];
      info.nextUrl = nextLink(document);
    }
    return info;
  }

  // The play button of a page's recording starts it in the dock (resuming it if it is already docked)
  function startFromCard(button) {
    var wrap = button.closest('.ts-play-wrap');
    var a = wrap && wrap.previousElementSibling;
    if (!a || a.tagName !== 'AUDIO') {
      return;
    }
    if (current && current.src === a.getAttribute('src')) {
      play();
      return;
    }
    load(describe(a), 0);
    play();
  }

  // --- Saving for a normal page load ----------------------------------------

  function save() {
    if (!current) {
      return;
    }
    var state = {
      src: current.src, title: current.title, teacher: current.teacher,
      recording: current.recording, pageUrl: current.pageUrl,
      nextUrl: current.nextUrl, queue: current.queue,
      time: audio.currentTime || pendingTime
    };
    try {
      window.sessionStorage.setItem(KEY, JSON.stringify(state));
    } catch (e) {
      // Private browsing: the dock just does not come back
    }
  }

  function restore() {
    try {
      var saved = JSON.parse(window.sessionStorage.getItem(KEY));
      if (saved && saved.src) {
        load(saved, saved.time);
      }
    } catch (e) {
      // Nothing saved, or it is not ours
    }
  }

  // --- Moving on when a recording ends ---------------------------------------

  function fetchPage(url) {
    return fetch(url, {credentials: 'same-origin', headers: {Accept: 'text/html'}})
      .then(function (response) {
        var type = response.headers.get('Content-Type') || '';
        if (!response.ok || type.indexOf('text/html') < 0) {
          throw new Error('not a page');
        }
        return response.text().then(function (html) {
          return {doc: new DOMParser().parseFromString(html, 'text/html'), url: response.url};
        });
      });
  }

  // The dock's recording ended: the next part, else the first recording of the next perek
  function advance(hops) {
    if (!current) {
      return;
    }
    if (current.queue.length) {
      var following = current.queue[0];
      following.pageUrl = current.pageUrl;
      following.nextUrl = current.nextUrl;
      following.queue = current.queue.slice(1);
      var onPage = current.pageUrl === shownPath;
      load(following, 0);
      play();
      announce('Playing ' + following.title);
      if (onPage) {
        revealCard();
      }
      return;
    }
    var url = current.nextUrl;
    if (!url || (hops || 0) > 5) {
      return;
    }
    var finishedPage = current.pageUrl;
    fetchPage(url).then(function (result) {
      var list = recordingsOf(result.doc);
      var next = nextLink(result.doc, result.url);
      if (!list.length) {
        // A perek with no recording: skip it
        current.nextUrl = next;
        current.pageUrl = url;
        advance((hops || 0) + 1);
        return;
      }
      var first = list[0];
      first.pageUrl = url;
      first.nextUrl = next;
      first.queue = list.slice(1);
      load(first, 0);
      play();
      announce('Playing ' + first.title);
      if (finishedPage === shownPath) {
        navigate(url); // the visitor is reading along: the text follows the audio
      }
    }).catch(function () { /* stay at the end of this recording */ });
  }

  // --- Soft navigation -------------------------------------------------------

  function waitForStyles(doc) {
    var waits = [];
    each(doc.querySelectorAll('head link[rel="stylesheet"]'), function (link) {
      var href = link.href;
      var present = Array.prototype.some.call(
        document.querySelectorAll('head link[rel="stylesheet"]'),
        function (old) { return old.href === href; });
      if (present) {
        return;
      }
      var added = document.createElement('link');
      added.rel = 'stylesheet';
      added.href = href;
      waits.push(new Promise(function (resolve) {
        added.onload = resolve;
        added.onerror = resolve;
        window.setTimeout(resolve, 3000);
      }));
      document.head.appendChild(added);
    });
    return Promise.all(waits);
  }

  function runScripts(container) {
    each(container.querySelectorAll('script'), function (old) {
      var fresh = document.createElement('script');
      each(old.attributes, function (attr) {
        fresh.setAttribute(attr.name, attr.value);
      });
      fresh.textContent = old.textContent;
      old.parentNode.replaceChild(fresh, old);
    });
  }

  // Scripts after <main> (the page's {% block scripts %}): load the ones this page
  // does not have yet, in order, and run again the ones marked data-page-script,
  // which bind to elements of their page.
  function syncScripts(doc) {
    var loaded = Array.prototype.map.call(
      document.querySelectorAll('script[src]'), function (s) { return s.src; });
    each(doc.querySelectorAll('body script[src]'), function (old) {
      if (old.closest('main')) {
        return; // runScripts did it
      }
      var again = old.hasAttribute('data-page-script');
      if (!again && loaded.indexOf(old.src) >= 0) {
        return;
      }
      each(document.querySelectorAll('script[data-page-script]'), function (prev) {
        if (prev.src === old.src) {
          prev.parentNode.removeChild(prev);
        }
      });
      var fresh = document.createElement('script');
      each(old.attributes, function (attr) {
        fresh.setAttribute(attr.name, attr.value);
      });
      fresh.async = false;
      document.body.appendChild(fresh);
    });
  }

  function hardNavigate(url) {
    save();
    window.location.href = url;
  }

  function navigate(url, options) {
    options = options || {};
    var target = new URL(url, location.href);
    var token = ++navToken;
    return fetchPage(target.href).then(function (result) {
      if (token !== navToken) {
        return;
      }
      var layout = document.body.getAttribute('data-layout');
      var main = result.doc.querySelector('main');
      if (!main || result.doc.body.getAttribute('data-layout') !== layout ||
          layout !== 'study' || new URL(result.url).origin !== location.origin) {
        hardNavigate(target.href);
        return;
      }
      return waitForStyles(result.doc).then(function () {
        if (token !== navToken) {
          return;
        }
        var here = document.querySelector('main');
        var swapped = document.importNode(main, true);
        here.innerHTML = swapped.innerHTML;
        runScripts(here);
        syncScripts(result.doc);
        document.title = result.doc.title || document.title;
        var finalUrl = new URL(result.url);
        shownPath = finalUrl.pathname + finalUrl.search;
        if (!options.pop) {
          window.history.pushState({dock: true}, '', finalUrl.pathname + finalUrl.search + target.hash);
          window.scrollTo(0, 0);
        }
        if (!softUsed) {
          softUsed = true;
          window.addEventListener('popstate', onPop);
        }
        here.setAttribute('tabindex', '-1');
        here.focus({preventScroll: true});
        syncCards();
      });
    }).catch(function () {
      hardNavigate(target.href);
    });
  }

  function onPop() {
    var path = location.pathname + location.search;
    if (path === shownPath) {
      return; // only the #hash changed
    }
    navigate(location.href, {pop: true});
  }

  document.addEventListener('click', function (event) {
    var card = event.target.closest && event.target.closest('[data-card-action="play"]');
    if (card) {
      startFromCard(card);
      return;
    }
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey || !current) {
      return;
    }
    var a = event.target.closest && event.target.closest('a[href]');
    if (!a || (a.target && a.target !== '_self') || a.hasAttribute('download') ||
        a.origin !== location.origin) {
      return;
    }
    if (a.pathname === location.pathname && a.search === location.search) {
      return; // same page: let the browser handle the #hash
    }
    event.preventDefault();
    navigate(a.href);
  });

  // --- Dock controls ---------------------------------------------------------

  dock.addEventListener('click', function (event) {
    var button = event.target.closest('[data-dock-action]');
    if (!button) {
      return;
    }
    var action = button.getAttribute('data-dock-action');
    if (action === 'toggle') {
      if (audio.paused) {
        play();
      } else {
        audio.pause();
      }
    } else if (action === 'back' || action === 'forward') {
      if (audio.readyState >= 1) {
        var span = action === 'back' ? -SKIP : SKIP;
        var end = isFinite(audio.duration) ? audio.duration : Infinity;
        audio.currentTime = Math.min(Math.max(audio.currentTime + span, 0), end);
      }
    } else if (action === 'close') {
      clear();
    }
  });

  els.seek.addEventListener('input', function () {
    seeking = true;
    els.elapsed.textContent = format(parseFloat(els.seek.value));
  });
  els.seek.addEventListener('change', function () {
    seeking = false;
    if (audio.readyState >= 1) {
      audio.currentTime = parseFloat(els.seek.value);
    } else {
      pendingTime = parseFloat(els.seek.value);
    }
  });

  audio.addEventListener('loadedmetadata', function () {
    if (pendingTime) {
      audio.currentTime = pendingTime;
      pendingTime = 0;
    }
    renderTime();
  });
  audio.addEventListener('timeupdate', renderTime);
  audio.addEventListener('durationchange', renderTime);
  audio.addEventListener('play', renderPlay);
  audio.addEventListener('pause', renderPlay);
  audio.addEventListener('ended', function () {
    renderPlay();
    advance(0);
  });

  // Lock screens and headphones
  audio.addEventListener('play', function () {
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
        advance(0);
      });
    } catch (e) {
      // An older browser without one of the actions
    }
  });

  window.addEventListener('pagehide', save);
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState === 'hidden') {
      save();
    }
  });

  restore();
  syncCards();
})();
