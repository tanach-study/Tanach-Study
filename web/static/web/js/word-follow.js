/* Word by word with the טעמים (spec 50, J11a/J31b). While a טעמים reading plays
 * (an <audio data-teamim-reading>), each word lights up as it is read: in the
 * perek text and in both columns of the תיקון.
 *
 * - The timings are fetched once per reading on its first play
 *   (/teamim/<id>/timings.json, checked timings only, cached for everyone; 404
 *   means none, and then nothing happens).
 * - Words are counted the way the server counts them (tssite.transcripts.text
 *   .verse_words): split on white space, so a maqaf pair is one word; a lone
 *   ׀, פ or ס and a bracketed note are not words. In the תיקון's plain column
 *   the maqaf is a space, so one word there may be two pieces.
 * - The highlight is a CSS Custom Highlight over ranges of the page's own text
 *   nodes (as Sefaria does), so no span is added inside the text and nothing
 *   breaks a letter from its marks. Browsers without it get the whole pasuk.
 * - It runs on requestAnimationFrame while playing, not on timeupdate.
 */
(function () {
  "use strict";
  var MARKS = /[\u0591-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7]/g;
  var MAQAF = "\u05BE";
  var SKIP = { "\u05C0": 1, "פ": 1, "ס": 1, "{פ}": 1, "{ס}": 1 };
  var IGNORE = ".vnum, .verse-num, .pmark, .see-it-eye, b, sup, button";
  var HIGHLIGHT = "teamim-word";
  var canHighlight = typeof CSS !== "undefined" && CSS.highlights && typeof Highlight === "function";
  var cache = {};

  function isWord(token) {
    var bare = token.replace(MARKS, "");
    return !SKIP[bare] && bare.charAt(0) !== "[" && bare.charAt(0) !== "(";
  }

  // Every word-like token in the element's own text, with where it is
  function tokens(element) {
    var found = [];
    var walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT, {
      acceptNode: function (node) {
        var parent = node.parentElement;
        return parent && parent.closest(IGNORE) && element.contains(parent.closest(IGNORE))
          ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT;
      }
    });
    var node;
    while ((node = walker.nextNode())) {
      var re = /\S+/g, m;
      while ((m = re.exec(node.data))) {
        found.push({ node: node, start: m.index, end: m.index + m[0].length, text: m[0] });
      }
    }
    return found.filter(function (t) { return isWord(t.text); });
  }

  function range(first, last) {
    var r = document.createRange();
    r.setStart(first.node, first.start);
    r.setEnd(last.node, last.end);
    return r;
  }

  function columns(verseNode) {
    var inner = verseNode.querySelectorAll(".tikkun-marks, .tikkun-plain, .he-text");
    return inner.length ? Array.prototype.slice.call(inner) : [verseNode];
  }

  // word index -> list of ranges, for one pasuk element (rebuilt when the
  // text was replaced, e.g. by the טעמים on/off switch)
  function wordMap(verseNode) {
    var saved = verseNode.__teamimWords;
    if (saved && saved.check.every(function (t) { return t.node.isConnected; })) return saved;
    var cols = columns(verseNode);
    var full = null;
    var lists = cols.map(function (col) { return { col: col, toks: tokens(col) }; });
    lists.forEach(function (l) { if (!l.col.classList.contains("tikkun-plain")) full = full || l.toks; });
    var words = [];
    lists.forEach(function (l) {
      var toks = l.toks;
      if (!l.col.classList.contains("tikkun-plain") || !full) {
        toks.forEach(function (t, i) { (words[i] = words[i] || []).push(range(t, t)); });
        return;
      }
      // The scroll column: a maqaf pair of the full text is two pieces here
      var pieces = full.map(function (t) { return t.text.split(MAQAF).filter(Boolean).length || 1; });
      var total = pieces.reduce(function (a, b) { return a + b; }, 0);
      if (total !== toks.length) return; // ketiv/qere changed the count: skip this column
      var at = 0;
      pieces.forEach(function (n, i) {
        (words[i] = words[i] || []).push(range(toks[at], toks[at + n - 1]));
        at += n;
      });
    });
    var check = [];
    lists.forEach(function (l) { if (l.toks.length) check.push(l.toks[0]); });
    verseNode.__teamimWords = { words: words, check: check };
    return verseNode.__teamimWords;
  }

  function verseNode(chapter, verse, own) {
    var exact = document.querySelector('[data-chapter="' + chapter + '"][data-verse="' + verse + '"]:not([hidden])');
    if (exact) return exact;
    if (chapter !== own) return null;
    return document.querySelector('.verse-view [data-verse="' + verse + '"], .verse[data-verse="' + verse + '"]');
  }

  function find(words, ms) {
    var lo = 0, hi = words.length - 1, found = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (words[mid][3] <= ms) { found = mid; lo = mid + 1; } else { hi = mid - 1; }
    }
    return found;
  }

  var shownVerse = null;
  // J11b (spec 80, Integration 02): tell the linear-English gloss (linear-follow.js,
  // LINEAR_FOLLOW_ENABLED, D-14) which word is being read: {verse, word} with the
  // word's index in the pasuk, or null when nothing is. Only for this page's perek.
  var lastWord = "";
  function announce(detail) {
    var key = detail ? detail.verse + ":" + detail.word : "";
    if (key === lastWord) return;
    lastWord = key;
    document.dispatchEvent(new CustomEvent("ts:word", { detail: detail }));
  }

  function clear() {
    if (canHighlight) CSS.highlights.delete(HIGHLIGHT);
    if (shownVerse) shownVerse.classList.remove("teamim-verse-now");
    shownVerse = null;
    announce(null);
  }

  function show(data, i) {
    if (i < 0) { clear(); return; }
    var w = data.words[i];
    if (!data.chapter || String(w[0]) === String(data.chapter)) {
      announce({ chapter: w[0], verse: w[1], word: w[2] });
    } else {
      announce(null);
    }
    var node = verseNode(w[0], w[1], data.chapter);
    if (!node) { clear(); return; }
    if (node !== shownVerse) {
      if (shownVerse) shownVerse.classList.remove("teamim-verse-now");
      shownVerse = node;
      if (!canHighlight) node.classList.add("teamim-verse-now");
      var box = node.getBoundingClientRect();
      if (box.top < 80 || box.bottom > window.innerHeight - 80) {
        var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
        node.scrollIntoView({ block: "center", behavior: reduce ? "auto" : "smooth" });
      }
    }
    if (!canHighlight) return;
    var ranges = wordMap(node).words[w[2]];
    if (ranges && ranges.length) {
      var h = new Highlight();
      ranges.forEach(function (r) { h.add(r); });
      CSS.highlights.set(HIGHLIGHT, h);
    } else {
      CSS.highlights.delete(HIGHLIGHT);
    }
  }

  function follow(audio, data) {
    var frame = 0, current = -2;
    function tick() {
      var i = find(data.words, audio.currentTime * 1000);
      if (i !== current) { current = i; show(data, i); }
      frame = audio.paused ? 0 : requestAnimationFrame(tick);
    }
    function start() { if (!frame) frame = requestAnimationFrame(tick); }
    audio.addEventListener("play", start);
    audio.addEventListener("seeked", function () { current = -2; if (!frame) tick(); });
    audio.addEventListener("pause", function () { if (frame) cancelAnimationFrame(frame); frame = 0; announce(null); });
    audio.addEventListener("ended", function () { clear(); current = -2; });
    start();
  }

  document.addEventListener("play", function (event) {
    var audio = event.target;
    if (!audio || audio.tagName !== "AUDIO") return;
    var id = audio.getAttribute("data-teamim-reading");
    if (!id || cache[id]) return;
    cache[id] = true;
    fetch("/teamim/" + encodeURIComponent(id) + "/timings.json", { credentials: "omit" })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (data) { if (data && data.words && data.words.length) follow(audio, data); })
      .catch(function () { /* no timings: nothing to follow */ });
  }, true);

  window.tsWordFollow = { tokens: tokens, wordMap: wordMap };
})();
