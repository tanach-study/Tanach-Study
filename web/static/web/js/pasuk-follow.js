/* Follow the pasuk (spec 49, J12). When a class with confirmed pasuk markers
 * plays, the pasuk the teacher is on is highlighted in the text on the page
 * and gently scrolled into view. The markers are fetched once per recording
 * on its first play (/transcripts/<id>/markers.json, cached for everyone; a
 * 404 means none). A "Follow the pasuk" button under the player turns it off
 * and on; the choice stays in this browser. */
(function () {
  "use strict";
  var script = document.querySelector("script[data-pasuk-follow]");
  var label = (script && script.dataset.tFollow) || "Follow the pasuk";
  var KEY = "ts-pasuk-follow";
  var cache = {};
  var lastScroll = 0;
  var userScrolled = 0;

  function enabled() {
    try { return localStorage.getItem(KEY) !== "off"; } catch (e) { return true; }
  }
  function remember(on) {
    try { localStorage.setItem(KEY, on ? "on" : "off"); } catch (e) { /* private mode */ }
  }

  window.addEventListener("scroll", function () {
    if (Date.now() - lastScroll > 800) userScrolled = Date.now();
  }, { passive: true });

  function verseNode(chapter, verse, own) {
    var withChapter = document.querySelector(
      '[data-chapter="' + chapter + '"][data-verse="' + verse + '"]:not([hidden])'
    );
    if (withChapter) return withChapter;
    // The perek page's text has no chapter on each pasuk: it is the recording's own perek
    if (own !== chapter) return null;
    return document.querySelector('.verse-view [data-verse="' + verse + '"], .verse[data-verse="' + verse + '"]');
  }

  function find(markers, ms) {
    var lo = 0, hi = markers.length - 1, found = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (markers[mid][0] <= ms) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
    }
    return found;
  }

  function attach(audio, data) {
    var button = document.createElement("button");
    button.type = "button";
    button.className = "pasuk-follow";
    button.textContent = label;
    button.setAttribute("aria-pressed", enabled() ? "true" : "false");
    audio.insertAdjacentElement("afterend", button);
    var current = null;
    function clear() {
      if (current) current.classList.remove("pasuk-now");
      current = null;
    }
    button.addEventListener("click", function () {
      var on = button.getAttribute("aria-pressed") !== "true";
      button.setAttribute("aria-pressed", on ? "true" : "false");
      remember(on);
      if (!on) clear(); else update();
    });
    function update() {
      if (button.getAttribute("aria-pressed") !== "true") return;
      var i = find(data.markers, audio.currentTime * 1000);
      var node = i < 0 ? null : verseNode(data.markers[i][1], data.markers[i][2], data.chapter);
      if (node === current) return;
      clear();
      if (!node) return;
      current = node;
      node.classList.add("pasuk-now");
      // Gently, and not while the listener is scrolling on their own
      if (Date.now() - userScrolled > 5000) {
        var box = node.getBoundingClientRect();
        if (box.top < 80 || box.bottom > window.innerHeight - 80) {
          lastScroll = Date.now();
          var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
          node.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
        }
      }
    }
    audio.addEventListener("timeupdate", update);
    audio.addEventListener("seeked", update);
    update();
  }

  document.addEventListener("play", function (event) {
    var audio = event.target;
    if (!audio || audio.tagName !== "AUDIO") return;
    var id = audio.getAttribute("data-recording-id");
    if (!id || cache[id]) return;
    cache[id] = true;
    fetch("/transcripts/" + encodeURIComponent(id) + "/markers.json", { credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data && data.markers && data.markers.length) attach(audio, data); })
      .catch(function () { /* no markers: nothing to follow */ });
  }, true);
})();
