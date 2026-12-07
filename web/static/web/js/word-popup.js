/*
 * Tap a Hebrew word, see its dictionary form and meaning (spec 39).
 *
 * Off until the "Tap a word" choice is on (text-prefs.js sets data-words="on"
 * on the text viewer) and only on pages where the setting WORD_MEANINGS_ENABLED
 * put data-words-enabled on it. The learner's browser asks www.sefaria.org's
 * lexicon (api/words) for the word, with the verse so the right entry comes
 * first, and keeps the answer in sessionStorage so a word is asked only once per
 * visit. The pop-up is built with textContent only: nothing from the answer is
 * ever treated as HTML.
 */
(function () {
  'use strict';

  var viewer = document.querySelector('[data-words-enabled]');
  var lexicon = window.tsLexicon;
  if (!viewer || !lexicon) {
    return;
  }
  var book = viewer.getAttribute('data-lexicon-book');
  var perek = viewer.getAttribute('data-perek');
  var say = function (name) { return viewer.getAttribute('data-t-' + name) || ''; };
  var popup = null;
  var opener = null;
  var token = 0;

  function caretAt(x, y) {
    if (document.caretPositionFromPoint) {
      var position = document.caretPositionFromPoint(x, y);
      return position ? { node: position.offsetNode, offset: position.offset } : null;
    }
    if (document.caretRangeFromPoint) {
      var range = document.caretRangeFromPoint(x, y);
      return range ? { node: range.startContainer, offset: range.startOffset } : null;
    }
    return null;
  }

  function verseOf(node) {
    var el = node.parentElement && node.parentElement.closest('[data-verse]');
    return el ? el.getAttribute('data-verse') : '';
  }

  function cached(key) {
    try {
      var raw = window.sessionStorage.getItem(key);
      return raw ? JSON.parse(raw) : null;
    } catch (e) {
      return null;
    }
  }

  function remember(key, value) {
    try {
      window.sessionStorage.setItem(key, JSON.stringify(value));
    } catch (e) {
      // storage full or off: ask again next time
    }
  }

  function lookup(word, verse) {
    var ref = book && perek && verse ? book + '.' + perek + '.' + verse : '';
    var key = 'ts.lex:' + word + '|' + ref;
    var hit = cached(key);
    if (hit) {
      return Promise.resolve(hit);
    }
    var url = 'https://www.sefaria.org/api/words/' + encodeURIComponent(word) + '?never_split=1' +
      (ref ? '&lookup_ref=' + encodeURIComponent(ref) : '');
    var controller = window.AbortController ? new AbortController() : null;
    var timer = window.setTimeout(function () { if (controller) { controller.abort(); } }, 8000);
    return fetch(url, controller ? { signal: controller.signal } : {}).then(function (response) {
      window.clearTimeout(timer);
      if (!response.ok) {
        throw new Error('lexicon ' + response.status);
      }
      return response.json();
    }).then(function (answer) {
      var parsed = lexicon.parse(answer);
      remember(key, parsed);
      return parsed;
    });
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) { node.className = className; }
    if (text) { node.textContent = text; }
    return node;
  }

  function close() {
    token += 1;
    if (popup) {
      popup.remove();
      popup = null;
      if (opener && opener.focus && document.contains(opener)) {
        opener.focus();
      }
    }
  }

  function open(rect, word) {
    close();
    popup = el('div', 'word-popup');
    popup.setAttribute('role', 'dialog');
    popup.setAttribute('aria-label', word.word);
    popup.tabIndex = -1;
    var head = el('div', 'word-popup-head');
    var title = el('span', 'word-popup-word', word.word);
    title.lang = 'he';
    title.dir = 'rtl';
    var button = el('button', 'word-popup-close', '×');
    button.type = 'button';
    button.setAttribute('aria-label', say('close'));
    button.addEventListener('click', close);
    head.appendChild(title);
    head.appendChild(button);
    var body = el('div', 'word-popup-body', say('loading'));
    body.setAttribute('aria-live', 'polite');
    popup.appendChild(head);
    popup.appendChild(body);
    document.body.appendChild(popup);
    var width = popup.offsetWidth;
    var left = rect.left + window.scrollX + rect.width / 2 - width / 2;
    var max = window.scrollX + document.documentElement.clientWidth - width - 8;
    popup.style.left = Math.max(window.scrollX + 8, Math.min(left, max)) + 'px';
    popup.style.top = rect.bottom + window.scrollY + 8 + 'px';
    return body;
  }

  function show(body, parsed, word, verse) {
    body.textContent = '';
    if (!parsed.entries.length) {
      body.appendChild(el('p', 'word-popup-none', say('none')));
    }
    parsed.entries.forEach(function (entry) {
      var section = el('section', 'word-popup-entry');
      var line = el('p', 'word-popup-root');
      line.appendChild(el('span', 'word-popup-label', say('root') + ': '));
      var hebrew = el('span', 'word-popup-hebrew', entry.headword);
      hebrew.lang = 'he';
      hebrew.dir = 'rtl';
      line.appendChild(hebrew);
      var detail = [entry.transliteration, entry.kind].filter(Boolean).join(' · ');
      if (detail) { line.appendChild(el('span', 'word-popup-detail', ' ' + detail)); }
      section.appendChild(line);
      var list = el('ul', 'word-popup-meanings');
      list.lang = 'en';
      list.dir = 'ltr';
      entry.meanings.forEach(function (meaning) {
        var item = el('li', '', meaning);
        item.lang = 'en';
        item.dir = 'ltr';
        list.appendChild(item);
      });
      section.appendChild(list);
      body.appendChild(section);
    });
    var foot = el('p', 'word-popup-foot');
    foot.appendChild(document.createTextNode(say('source') + ' · '));
    var link = el('a', '', say('more'));
    link.href = 'https://www.sefaria.org/' + (book && perek ? book + '.' + perek + (verse ? '.' + verse : '') : 'texts') + '?lang=bi';
    link.target = '_blank';
    link.rel = 'noopener';
    foot.appendChild(link);
    body.appendChild(foot);
  }

  viewer.addEventListener('click', function (event) {
    if (viewer.getAttribute('data-words') !== 'on' || event.defaultPrevented) {
      return;
    }
    var target = event.target;
    if (!target.closest || !target.closest('.he-text') || target.closest('a, button')) {
      return;
    }
    var selection = window.getSelection && window.getSelection();
    if (selection && !selection.isCollapsed) {
      return;
    }
    var caret = caretAt(event.clientX, event.clientY);
    if (!caret || caret.node.nodeType !== 3) {
      return;
    }
    var word = lexicon.wordAt(caret.node.data, caret.offset);
    if (!word) {
      return;
    }
    var range = document.createRange();
    range.setStart(caret.node, word.start);
    range.setEnd(caret.node, word.end);
    var verse = verseOf(caret.node);
    opener = target.closest('.he-text');
    var body = open(range.getBoundingClientRect(), word);
    var mine = token;
    lookup(word.lookup, verse).then(function (parsed) {
      if (mine === token && popup) {
        show(body, parsed, word, verse);
      }
    }, function () {
      if (mine === token && popup) {
        body.textContent = say('error');
      }
    });
    popup.focus();
  });

  document.addEventListener('keydown', function (event) {
    if (event.key === 'Escape' && popup) {
      close();
    }
  });
  document.addEventListener('click', function (event) {
    if (popup && !popup.contains(event.target) && !(event.target.closest && event.target.closest('.he-text'))) {
      close();
    }
  });
})();
