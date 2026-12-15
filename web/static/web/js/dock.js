/*
 * The player dock. One <audio> lives in the dock (templates/web/partials/dock.html),
 * outside <main>, so a recording keeps playing while a visitor moves between pages.
 *
 * - While audio is playing or docked, a click on a link to another study page is
 *   a "soft" navigation: the page is fetched and only <main> is swapped. Any other
 *   page (the marketing pages, a failed fetch) is a normal page load.
 * - Leaving a page hands the playing recording to the dock; arriving on the page
 *   of the docked recording hands it back to that page's own player.
 * - A normal page load stops audio, so the dock is saved in sessionStorage and
 *   comes back paused at the same place.
 * - When a recording ends, the next part of the perek, or the next perek (the
 *   page's rel="next" link), plays.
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

  // What the dock holds: {src, title, teacher, pageUrl, nextUrl, queue: [{src, title, teacher}]}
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

  function isRecording(a) {
    return a.hasAttribute('data-title');
  }

  function playingPageAudio() {
    var found = null;
    each(pageAudios(), function (a) {
      if (!a.paused && !found) {
        found = a;
      }
    });
    return found;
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
      teacher: a.getAttribute('data-teacher') || ''
    };
  }

  // The recordings of a page in order (the parts of a perek)
  function recordingsOf(root) {
    var list = [];
    each(root.querySelectorAll('main audio[data-title][src]'), function (a) {
      list.push(track(a));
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

  function load(track, time) {
    current = {
      src: track.src,
      title: track.title,
      teacher: track.teacher,
      pageUrl: track.pageUrl || '',
      nextUrl: track.nextUrl || '',
      queue: track.queue || []
    };
    pendingTime = time || 0;
    audio.src = track.src;
    audio.preload = 'metadata';
    render();
  }

  function clear() {
    audio.pause();
    audio.removeAttribute('src');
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

  // --- Saving for a normal page load ----------------------------------------

  function save() {
    var a = playingPageAudio();
    var state = null;
    if (a && isRecording(a)) {
      state = describe(a);
      state.time = a.currentTime;
    } else if (current) {
      state = {
        src: current.src, title: current.title, teacher: current.teacher,
        pageUrl: current.pageUrl, nextUrl: current.nextUrl, queue: current.queue,
        time: audio.currentTime || pendingTime
      };
    }
    try {
      if (state) {
        window.sessionStorage.setItem(KEY, JSON.stringify(state));
      }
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

  // --- Handing over between a page's player and the dock ---------------------

  // What to dock for a page recording: it, what follows it on the page, and
  // where the next perek is.
  function describe(a) {
    var all = recordingsOf(document);
    var index = -1;
    all.forEach(function (t, i) {
      if (t.src === a.getAttribute('src')) {
        index = i;
      }
    });
    var info = track(a);
    info.pageUrl = shownPath;
    info.nextUrl = nextLink(document);
    info.queue = index >= 0 ? all.slice(index + 1) : [];
    return info;
  }

  // Before the page is swapped: the playing recording moves into the dock
  function handOff() {
    var a = playingPageAudio();
    if (!a || !isRecording(a)) {
      return;
    }
    var info = describe(a);
    var time = a.currentTime;
    var rate = a.playbackRate;
    load(info, time);
    audio.defaultPlaybackRate = rate;
    audio.playbackRate = rate;
    a.pause();
    audio.play().catch(function () { renderPlay(); });
  }

  // After a page is shown: if it has the docked recording, its own player takes
  // over (playing, if the dock was playing)
  function adopt() {
    if (!current) {
      return;
    }
    var match = null;
    each(pageAudios(), function (a) {
      if (!match && isRecording(a) && a.getAttribute('src') === current.src) {
        match = a;
      }
    });
    if (!match) {
      return;
    }
    var wasPlaying = !audio.paused;
    var time = audio.currentTime || pendingTime;
    var rate = audio.playbackRate;
    var holder = match.closest('[data-part]');
    var tab = holder && holder.hidden && document.querySelector(
      '[data-action="select-part"][data-index="' + holder.getAttribute('data-part') + '"]');
    if (tab) {
      tab.click();
    }
    clear();
    var seekTo = function () {
      try {
        match.currentTime = time;
      } catch (e) {
        // Not seekable yet
      }
    };
    if (match.readyState >= 1) {
      seekTo();
    } else {
      match.addEventListener('loadedmetadata', seekTo, {once: true});
    }
    if (wasPlaying) {
      match.playbackRate = rate;
      match.play().catch(function () { /* the visitor can press play */ });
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
  function advanceDock(hops) {
    if (!current) {
      return;
    }
    if (current.queue.length) {
      var following = current.queue[0];
      following.pageUrl = current.pageUrl;
      following.nextUrl = current.nextUrl;
      following.queue = current.queue.slice(1);
      load(following, 0);
      audio.play().catch(renderPlay);
      announce('Playing ' + following.title);
      adopt();
      return;
    }
    var url = current.nextUrl;
    if (!url || (hops || 0) > 5) {
      return;
    }
    fetchPage(url).then(function (result) {
      var list = recordingsOf(result.doc);
      var next = nextLink(result.doc, result.url);
      if (!list.length) {
        // A perek with no recording: skip it
        current.nextUrl = next;
        current.pageUrl = url;
        advanceDock((hops || 0) + 1);
        return;
      }
      var first = list[0];
      first.pageUrl = url;
      first.nextUrl = next;
      first.queue = list.slice(1);
      load(first, 0);
      audio.play().catch(renderPlay);
      announce('Playing ' + first.title);
      adopt();
    }).catch(function () { /* stay at the end of this recording */ });
  }

  // A recording ended in the page: the next part of it, else the next perek
  function advancePage(a) {
    var all = recordingsOf(document);
    var index = -1;
    all.forEach(function (t, i) {
      if (t.src === a.getAttribute('src')) {
        index = i;
      }
    });
    if (index >= 0 && index + 1 < all.length) {
      var wanted = all[index + 1].src;
      each(pageAudios(), function (other) {
        if (other.getAttribute('src') === wanted && !other.dataset.advanced) {
          var holder = other.closest('[data-part]');
          var tab = holder && holder.hidden && document.querySelector(
            '[data-action="select-part"][data-index="' + holder.getAttribute('data-part') + '"]');
          if (tab) {
            tab.click();
          }
          other.currentTime = 0;
          other.play().catch(function () { /* the visitor can press play */ });
        }
      });
      return;
    }
    var next = nextLink(document);
    if (next) {
      navigate(next, {autoplay: true});
    }
  }

  // --- Soft navigation -------------------------------------------------------

  function active() {
    return !!(current || playingPageAudio());
  }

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
        handOff();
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
        adopt();
        if (options.autoplay) {
          var first = here.querySelector('audio[data-title]');
          if (first) {
            first.play().catch(function () { /* blocked: the visitor can press play */ });
          }
        }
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
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey ||
        event.shiftKey || event.altKey || !active()) {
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
        audio.play().catch(renderPlay);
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
    advanceDock(0);
  });

  // A page's own player starting stops the dock: one recording at a time
  document.addEventListener('play', function (event) {
    var a = event.target;
    if (a && a.tagName === 'AUDIO' && a !== audio && dock.contains(audio) && current) {
      clear();
    }
    if (a && a.tagName === 'AUDIO' && a !== audio) {
      a.removeAttribute('data-advanced');
    }
  }, true);

  document.addEventListener('ended', function (event) {
    var a = event.target;
    if (a && a.tagName === 'AUDIO' && a !== audio && isRecording(a) && a.closest('main')) {
      advancePage(a);
    }
  }, true);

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
        advanceDock(0);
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
  adopt();
})();
