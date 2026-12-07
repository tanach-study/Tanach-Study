/*
 * Reading a Hebrew word's meaning (spec 39). No page code here, so it can be
 * tested on its own with node (web/test_word_meanings.py): which word was tapped,
 * and how to turn Sefaria's /api/words/<word> answer into a short entry.
 *
 * Sefaria answers with every dictionary that knows the word (BDB, Jastrow, Klein,
 * Ben Yehuda...). The "BDB Augmented Strong" entries (from Open Scriptures) have
 * short plain-English meanings and the dictionary form, which is what a learner
 * with weak Hebrew needs, so those are used; the other dictionaries are long and
 * written in HTML.
 */
(function (root) {
  'use strict';

  // Letters and the marks that belong to them (vowels, טעמים, shin and sin dots),
  // but not the maqaf (U+05BE), paseq (U+05C0), sof pasuk (U+05C3) or nun hafukha (U+05C6)
  var IN_WORD = /[\u05D0-\u05EA\u0591-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7]/;
  var MARKS = /[\u0591-\u05BD\u05BF\u05C1\u05C2\u05C4\u05C5\u05C7]/g;
  var LEXICON = 'BDB Augmented Strong';
  var MAX_ENTRIES = 3;
  var MAX_MEANINGS = 8;

  var MORPHOLOGY = {
    'n-m': 'noun, masculine', 'n-f': 'noun, feminine', 'n-m-f': 'noun, masculine or feminine',
    'n': 'noun', 'v': 'verb', 'adj': 'adjective', 'adv': 'adverb', 'prep': 'preposition',
    'conj': 'conjunction', 'pron': 'pronoun', 'part': 'particle', 'interj': 'interjection',
    'n-pr': 'proper name', 'n-pr-m': 'proper name, man', 'n-pr-f': 'proper name, woman',
    'n-pr-loc': 'place name', 'n-pr-deity': 'name of God', 'adj-gent': 'adjective, of a people'
  };

  // The word at a position in a piece of text: {start, end, word, lookup} or null.
  // `lookup` is the word without vowels and טעמים (what the dictionary is asked).
  function wordAt(text, offset) {
    var at = offset;
    if (at >= text.length || !IN_WORD.test(text.charAt(at))) {
      at -= 1;
    }
    if (at < 0 || at >= text.length || !IN_WORD.test(text.charAt(at))) {
      return null;
    }
    var start = at;
    var end = at + 1;
    while (start > 0 && IN_WORD.test(text.charAt(start - 1))) { start -= 1; }
    while (end < text.length && IN_WORD.test(text.charAt(end))) { end += 1; }
    var word = text.slice(start, end);
    var lookup = word.replace(MARKS, '');
    if (!lookup) {
      return null;
    }
    return { start: start, end: end, word: word, lookup: lookup };
  }

  function plain(html) {
    return String(html).replace(/<[^>]*>/g, '').replace(/\s+/g, ' ').trim();
  }

  // The meanings in a (nested) list of senses, each with the verb stem it belongs to
  function meanings(senses, stem, out) {
    (senses || []).forEach(function (sense) {
      var here = (sense.grammar && sense.grammar.verbal_stem) || stem;
      var text = sense.definition ? plain(sense.definition) : '';
      if (text) {
        out.push(here ? here + ': ' + text : text);
      }
      meanings(sense.senses, here, out);
    });
    return out;
  }

  // Sefaria's answer (a list of entries) -> {entries: [...], source: {...}}
  function parse(answer) {
    var list = Array.isArray(answer) ? answer : [];
    var entries = [];
    var seen = {};
    list.forEach(function (raw) {
      if (!raw || raw.parent_lexicon !== LEXICON || entries.length >= MAX_ENTRIES) {
        return;
      }
      var key = String(raw.strong_number || '') + '|' + raw.headword;
      if (seen[key]) {
        return;
      }
      seen[key] = true;
      var content = raw.content || {};
      var found = meanings(content.senses, '', []);
      var unique = found.filter(function (m, i) { return found.indexOf(m) === i; });
      entries.push({
        headword: raw.headword || '',
        transliteration: raw.transliteration || '',
        strong: raw.strong_number ? String(raw.strong_number) : '',
        kind: MORPHOLOGY[content.morphology] || content.morphology || '',
        meanings: unique.slice(0, MAX_MEANINGS)
      });
    });
    return { entries: entries };
  }

  var api = { wordAt: wordAt, parse: parse };
  if (typeof module !== 'undefined' && module.exports) {
    module.exports = api;
  } else {
    root.tsLexicon = api;
  }
})(typeof window !== 'undefined' ? window : this);
