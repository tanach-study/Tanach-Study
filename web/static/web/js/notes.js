/*
 * Notes and highlights on the text of a perek (spec 56). Loaded only while
 * NOTES_ENABLED is on.
 *
 * The page is the same for everyone (it is cached). For a signed-in learner this
 * script asks /accounts/notes/ for their notes and highlights on this perek and
 * paints them; selecting Hebrew words opens a small toolbar: four highlight
 * colours and "Add note". A note can pin the moment of the class that is
 * playing ("at 12:40"). Signed out, the toolbar offers "Sign in to save notes"
 * and nothing is requested (see private.js).
 *
 * Highlights are painted with the CSS Custom Highlight API, so the text nodes
 * text-prefs.js rewrites (טעמים and vowels on or off) are never changed; where
 * the browser lacks it the whole verse is tinted instead.
 *
 * A word is a run between spaces that has a Hebrew letter in it (a paseq ׀ on
 * its own is not a word; maqaf-joined words are one): the same rule as
 * tssite/progress/notes.py, so print marks the same words.
 */
(function () {
  'use strict';

  var area = document.querySelector('[data-notes]');
  if (!area) { return; }
  // private.js may load after this script (both deferred): look it up when used
  var api = { get: function (u) { return window.tsPrivate.get(u); }, post: function (u, b) { return window.tsPrivate.post(u, b); } };
  var sefer = area.getAttribute('data-notes-sefer');
  var chapter = Number(area.getAttribute('data-notes-chapter'));
  var COLOURS = ['yellow', 'green', 'blue', 'pink'];
  var LETTER = /[\u05d0-\u05ea]/;
  var WHOLE = 999;
  var state = { signedIn: false, notes: [], highlights: [] };
  var toolbar = null;
  var supportsHighlights = Boolean(window.CSS && CSS.highlights && window.Highlight);

  function t(key, fallback) {
    return (window.tsT && tsT(key)) || fallback;
  }

  function words(text) {
    return text.split(/\s+/).filter(function (w) { return LETTER.test(w); });
  }

  function verseOf(node) {
    var element = node.nodeType === 3 ? node.parentNode : node;
    return element && element.closest ? element.closest('[data-verse]') : null;
  }

  function hebrewIn(verse) {
    return verse ? verse.querySelector('.he-text') : null;
  }

  // The index of the word at (node, offset) inside the verse's Hebrew text
  function wordIndex(he, node, offset, isEnd) {
    if (!he.contains(node)) {
      return isEnd ? WHOLE : 0;
    }
    var range = document.createRange();
    range.setStart(he, 0);
    range.setEnd(node, offset);
    var before = range.toString();
    var count = words(before).length;
    if (isEnd) { return Math.max(0, count - 1); }
    var midWord = before.length > 0 && !/\s$/.test(before) && LETTER.test(before.slice(-1));
    return midWord ? Math.max(0, count - 1) : count;
  }

  function selectedPassage() {
    var selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) { return null; }
    var range = selection.getRangeAt(0);
    if (!area.contains(range.commonAncestorContainer)) { return null; }
    var first = verseOf(range.startContainer);
    var last = verseOf(range.endContainer);
    if (!first || !last) { return null; }
    var heFirst = hebrewIn(first);
    var heLast = hebrewIn(last);
    if (!heFirst || !heLast) { return null; }
    var start = Number(first.getAttribute('data-verse'));
    var end = Number(last.getAttribute('data-verse'));
    if (!start || !end || end < start) { return null; }
    var passage = {
      book: sefer,
      chapter: chapter,
      verse_start: start,
      verse_end: end,
      word_start: wordIndex(heFirst, range.startContainer, range.startOffset, false),
      word_end: wordIndex(heLast, range.endContainer, range.endOffset, true)
    };
    if (start === end && passage.word_end < passage.word_start) { return null; }
    return { passage: passage, box: range.getBoundingClientRect() };
  }

  // The class playing (or paused partway) on the page, for "note at 12:40"
  function classMoment() {
    var players = document.querySelectorAll('audio[data-recording-id]');
    for (var i = 0; i < players.length; i++) {
      var audio = players[i];
      if (audio.currentTime > 0) {
        return { recording: Number(audio.getAttribute('data-recording-id')), at_ms: Math.floor(audio.currentTime * 1000) };
      }
    }
    return null;
  }

  function clock(ms) {
    var seconds = Math.floor(ms / 1000);
    var h = Math.floor(seconds / 3600);
    var m = Math.floor((seconds % 3600) / 60);
    var s = String(seconds % 60).padStart(2, '0');
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + s : m + ':' + s;
  }

  function hideToolbar() {
    if (toolbar && toolbar.parentNode) { toolbar.parentNode.removeChild(toolbar); }
    toolbar = null;
  }

  function button(label, className, onClick) {
    var b = document.createElement('button');
    b.type = 'button';
    b.textContent = label;
    if (className) { b.className = className; }
    b.addEventListener('mousedown', function (event) { event.preventDefault(); });
    b.addEventListener('click', onClick);
    return b;
  }

  function showToolbar(found) {
    hideToolbar();
    toolbar = document.createElement('div');
    toolbar.className = 'notes-toolbar';
    toolbar.setAttribute('role', 'toolbar');
    toolbar.setAttribute('aria-label', t('notes_toolbar', 'Notes'));
    if (!state.signedIn) {
      var next = encodeURIComponent(window.location.pathname);
      toolbar.appendChild(button(t('notes_sign_in', 'Sign in to save notes'), '', function () {
        window.location.href = '/accounts/login/?next=' + next;
      }));
    } else {
      COLOURS.forEach(function (colour) {
        var swatch = button('', 'swatch hl-' + colour, function () { addHighlight(found.passage, colour); });
        swatch.setAttribute('aria-label', t('notes_highlight_' + colour, 'Highlight ' + colour));
        toolbar.appendChild(swatch);
      });
      toolbar.appendChild(button(t('notes_add', 'Add note'), '', function () { openEditor(found.passage, null); }));
    }
    // Above the selection; the page may be right to left
    toolbar.style.top = Math.max(0, window.scrollY + found.box.top - 52) + 'px';
    toolbar.style.left = Math.max(8, window.scrollX + found.box.left) + 'px';
    document.body.appendChild(toolbar);
    var firstButton = toolbar.querySelector('button');
    if (firstButton && found.keyboard) { firstButton.focus(); }
  }

  function addHighlight(passage, colour) {
    hideToolbar();
    var body = Object.assign({ colour: colour }, passage);
    api.post('/accounts/notes/highlights/', body).then(function (result) {
      if (!result) { return; }
      state.highlights = state.highlights.concat(result.highlights);
      window.getSelection().removeAllRanges();
      paint();
    });
  }

  function openEditor(passage, note) {
    hideToolbar();
    var holder = verseElement(passage.verse_end);
    if (!holder) { return; }
    var form = document.createElement('form');
    form.className = 'note-editor';
    var box = document.createElement('textarea');
    box.setAttribute('dir', 'auto');
    box.setAttribute('aria-label', t('notes_text', 'Your note'));
    box.maxLength = 5000;
    box.value = note ? note.body : '';
    form.appendChild(box);
    var moment = note ? (note.recording ? { recording: note.recording, at_ms: note.at_ms } : null) : classMoment();
    var pin = null;
    if (moment) {
      var label = document.createElement('label');
      pin = document.createElement('input');
      pin.type = 'checkbox';
      pin.checked = Boolean(note ? note.recording : false);
      label.appendChild(pin);
      label.appendChild(document.createTextNode(t('notes_pin', 'Pin to the class at') + ' ' + clock(moment.at_ms)));
      form.appendChild(label);
    }
    var row = document.createElement('div');
    row.className = 'row-buttons';
    var save = document.createElement('button');
    save.type = 'submit';
    save.textContent = t('notes_save', 'Save');
    row.appendChild(save);
    row.appendChild(button(t('notes_cancel', 'Cancel'), '', function () { form.remove(); }));
    form.appendChild(row);
    form.addEventListener('submit', function (event) {
      event.preventDefault();
      var body = Object.assign({ body: box.value }, passage);
      if (note) { body.id = note.id; }
      if (moment && pin && pin.checked) {
        body.recording = moment.recording;
        body.at_ms = moment.at_ms;
      }
      api.post('/accounts/notes/', body).then(function (saved) {
        if (!saved) { return; }
        state.notes = state.notes.filter(function (n) { return n.id !== saved.id; }).concat([saved]);
        form.remove();
        drawNotes();
      });
    });
    holder.parentNode.insertBefore(form, holder.nextSibling);
    box.focus();
  }

  // The verse as the verse-by-verse Hebrew view shows it (where notes are listed)
  function verseElement(number) {
    return area.querySelector('#hebText [data-verse="' + number + '"]');
  }

  function drawNotes() {
    Array.prototype.forEach.call(area.querySelectorAll('.verse-notes'), function (list) { list.remove(); });
    var byVerse = {};
    state.notes.forEach(function (note) {
      (byVerse[note.verse_end] = byVerse[note.verse_end] || []).push(note);
    });
    Object.keys(byVerse).forEach(function (number) {
      var verse = verseElement(number);
      if (!verse) { return; }
      var list = document.createElement('ul');
      list.className = 'verse-notes';
      byVerse[number].forEach(function (note) {
        var item = document.createElement('li');
        item.className = 'verse-note';
        var text = document.createElement('p');
        text.setAttribute('dir', 'auto');
        text.textContent = note.body || t('notes_bookmark', 'Bookmark');
        item.appendChild(text);
        var actions = document.createElement('div');
        actions.className = 'note-actions';
        if (note.recording && note.at_ms !== null) {
          actions.appendChild(button(t('notes_play', 'Play from') + ' ' + clock(note.at_ms), '', function () { playFrom(note.recording, note.at_ms / 1000); }));
        }
        actions.appendChild(button(t('notes_edit', 'Edit'), '', function () { item.remove(); openEditor(passageOf(note), note); }));
        actions.appendChild(button(t('notes_delete', 'Delete'), '', function () {
          api.post('/accounts/notes/' + note.id + '/delete/', {}).then(function (result) {
            if (!result) { return; }
            state.notes = state.notes.filter(function (n) { return n.id !== note.id; });
            drawNotes();
          });
        }));
        item.appendChild(actions);
        list.appendChild(item);
      });
      verse.parentNode.insertBefore(list, verse.nextSibling);
    });
  }

  function passageOf(note) {
    return {
      book: sefer,
      chapter: note.chapter,
      verse_start: note.verse_start,
      verse_end: note.verse_end,
      word_start: note.word_start,
      word_end: note.word_end
    };
  }

  function playFrom(recording, seconds) {
    var audio = document.querySelector('audio[data-recording-id="' + recording + '"]');
    if (!audio) { return; }
    audio.currentTime = seconds;
    audio.play().catch(function () {});
    audio.scrollIntoView({ block: 'center' });
  }

  // A range over words [from, to] of the Hebrew text of a verse
  function wordRange(he, from, to) {
    var walker = document.createTreeWalker(he, NodeFilter.SHOW_TEXT);
    var index = -1;
    var range = document.createRange();
    var started = false;
    var node;
    while ((node = walker.nextNode())) {
      var re = /\S+/g;
      var match;
      while ((match = re.exec(node.data))) {
        if (!LETTER.test(match[0])) { continue; }
        index += 1;
        if (index === from) { range.setStart(node, match.index); started = true; }
        if (started && index <= to) { range.setEnd(node, match.index + match[0].length); }
      }
    }
    return started ? range : null;
  }

  function paint() {
    var ranges = {};
    COLOURS.forEach(function (c) { ranges[c] = []; });
    Array.prototype.forEach.call(area.querySelectorAll('.has-highlight'), function (v) { v.classList.remove('has-highlight'); });
    state.highlights.forEach(function (h) {
      Array.prototype.forEach.call(area.querySelectorAll('[data-verse="' + h.verse + '"]'), function (verse) {
        var he = hebrewIn(verse);
        if (!he) { return; }
        if (!supportsHighlights) {
          verse.classList.add('has-highlight');
          return;
        }
        var from = h.word_start === null ? 0 : h.word_start;
        var to = h.word_end === null ? WHOLE : h.word_end;
        var range = wordRange(he, from, to);
        if (range) { ranges[h.colour].push(range); }
      });
    });
    if (supportsHighlights) {
      COLOURS.forEach(function (c) {
        var highlight = new window.Highlight();
        ranges[c].forEach(function (range) { highlight.add(range); });
        CSS.highlights.set('ts-hl-' + c, highlight);
      });
    }
  }

  function onSelect(keyboard) {
    var found = selectedPassage();
    if (!found) { hideToolbar(); return; }
    found.keyboard = keyboard;
    showToolbar(found);
  }

  document.addEventListener('mouseup', function (event) {
    if (toolbar && toolbar.contains(event.target)) { return; }
    window.setTimeout(function () { onSelect(false); }, 0);
  });
  document.addEventListener('touchend', function () { window.setTimeout(function () { onSelect(false); }, 300); });
  document.addEventListener('keyup', function (event) {
    if (event.key === 'Escape') { hideToolbar(); } else if (event.shiftKey) { onSelect(true); }
  });

  // text-prefs.js rewrites the Hebrew when טעמים or vowels go on or off: paint again
  if (window.MutationObserver) {
    var pending = null;
    new MutationObserver(function () {
      window.clearTimeout(pending);
      pending = window.setTimeout(paint, 50);
    }).observe(area, { childList: true, subtree: true, characterData: true });
  }

  // ?recording=12&at=760 (from My notes' "Play from") opens the class there
  var query = new URLSearchParams(window.location.search);
  if (query.get('recording') && /^\d+$/.test(query.get('at') || '')) {
    var wanted = query.get('recording');
    var seconds = Number(query.get('at'));
    var audio = document.querySelector('audio[data-recording-id="' + wanted + '"]');
    if (audio) {
      audio.preload = 'metadata';
      audio.addEventListener('loadedmetadata', function () { audio.currentTime = seconds; }, { once: true });
    }
  }

  function start() {
    if (!window.tsPrivate) { return; }
    window.tsPrivate.whoami().then(function (me) {
    if (!me) { return; }
    state.signedIn = true;
    var url = '/accounts/notes/?book=' + encodeURIComponent(sefer) + '&chapter=' + chapter;
    return api.get(url).then(function (data) {
      if (!data) { return; }
      state.notes = data.notes || [];
      state.highlights = data.highlights || [];
      paint();
      drawNotes();
    });
    });
  }

  // Deferred scripts run before DOMContentLoaded, while the state is still
  // "interactive", so private.js (later in the page) is ready by then
  if (document.readyState === 'complete') {
    start();
  } else {
    document.addEventListener('DOMContentLoaded', start);
  }
})();
