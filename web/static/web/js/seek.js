/*
 * A link to a moment in a class: "#t=754&r=45" (seconds, recording id). Search
 * inside the classes links this way, and so can anyone. The address's fragment
 * never reaches the server, so the page stays the same cached page for all.
 *
 * The player of that recording is scrolled to and set to that second; it does
 * not start by itself (browsers block sound nobody asked for), the learner
 * presses play. Loaded only when TRANSCRIPT_SEARCH_ENABLED is on.
 */
(function () {
  'use strict';

  function parse(hash) {
    var out = {};
    hash.replace(/^#/, '').split('&').forEach(function (pair) {
      var bits = pair.split('=');
      if (bits.length === 2) {
        out[bits[0]] = decodeURIComponent(bits[1]);
      }
    });
    var t = parseFloat(out.t);
    var r = /^\d{1,12}$/.test(out.r || '') ? out.r : null;
    return isFinite(t) && t >= 0 && r ? { t: t, r: r } : null;
  }

  function seek() {
    var target = parse(window.location.hash || '');
    if (!target) {
      return;
    }
    var audio = document.querySelector('audio[data-recording-id="' + target.r + '"]');
    if (!audio) {
      return;
    }
    var holder = audio.closest('[data-part]');
    if (holder && holder.hidden) {
      holder.hidden = false;
    }
    function set() {
      try {
        audio.currentTime = target.t;
      } catch (e) {
        // Not seekable yet: the next metadata event tries again
      }
    }
    if (audio.readyState >= 1) {
      set();
    } else {
      audio.preload = 'metadata';
      audio.addEventListener('loadedmetadata', set, { once: true });
      audio.load();
    }
    var item = audio.closest('.rail-item') || audio;
    item.classList.add('seek-target');
    item.scrollIntoView({ block: 'center' });
    document.dispatchEvent(new CustomEvent('ts:seek', { detail: { recording: target.r, seconds: target.t } }));
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', seek);
  } else {
    seek();
  }
  window.addEventListener('hashchange', seek);
})();
