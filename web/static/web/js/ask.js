/* Ask (spec 52): send the question, show the answer and the classes to listen to.
 * The page is the same for everyone; nothing personal is read until the learner
 * chooses Ask a teacher (tsPrivate, signed in only). */
(function () {
  'use strict';

  var root = document.querySelector('[data-ask]');
  if (!root) { return; }
  var form = root.querySelector('[data-ask-form]');
  var input = root.querySelector('#ask-q');
  var status = root.querySelector('[data-ask-status]');
  var answer = root.querySelector('[data-ask-answer]');
  var none = root.querySelector('[data-ask-none]');
  var teacher = root.querySelector('[data-ask-teacher]');
  var siteKey = root.getAttribute('data-turnstile');
  var current = null;
  var widgets = {};

  function t(key, fallback) { return (window.tsT && tsT(key)) || fallback; }

  function el(tag, text, attrs) {
    var node = document.createElement(tag);
    if (text) { node.textContent = text; }
    Object.keys(attrs || {}).forEach(function (k) { node.setAttribute(k, attrs[k]); });
    return node;
  }

  function captcha(slot) {
    if (!siteKey || !window.turnstile) { return ''; }
    var box = root.querySelector('[data-captcha-slot="' + slot + '"]');
    if (!box) { return ''; }
    if (widgets[slot] === undefined) { widgets[slot] = window.turnstile.render(box, { sitekey: siteKey }); }
    return window.turnstile.getResponse(widgets[slot]) || '';
  }

  function post(url, body) {
    return fetch(url, {
      method: 'POST',
      credentials: 'omit',
      headers: { 'Content-Type': 'application/json', 'Accept': 'application/json' },
      body: JSON.stringify(body)
    }).then(function (r) { return r.json().then(function (data) { data.status = r.status; return data; }); });
  }

  function show(data) {
    current = data;
    answer.hidden = data.kind === 'no_match';
    none.hidden = data.kind !== 'no_match';
    teacher.hidden = true;
    root.querySelector('[data-ask-label]').textContent = data.label || '';
    root.querySelector('[data-ask-body]').textContent = data.body || '';
    var list = root.querySelector('[data-ask-listen]');
    list.textContent = '';
    (data.listen || []).forEach(function (item) {
      var li = el('li');
      var a = el('a', t('ask_listen', 'Listen') + ': ' + item.teacher + ', ' + item.label, { href: item.url });
      li.appendChild(a);
      li.appendChild(el('span', item.at, { 'class': 'ask-at', dir: 'ltr' }));
      if (item.quote) { li.appendChild(el('q', item.quote, { dir: 'auto' })); }
      list.appendChild(li);
    });
    // J19g: permitted outside teachers (links only, never part of the answer)
    var outside = root.querySelector('[data-ask-outside]');
    if (outside) {
      var olist = outside.querySelector('[data-ask-outside-list]');
      olist.textContent = '';
      (data.outside || []).forEach(function (item) {
        var li = el('li');
        li.appendChild(el('a', item.teacher + ', ' + item.title, { href: item.url, rel: 'noopener', target: '_blank' }));
        if (item.text) { li.appendChild(el('q', item.text, { dir: 'auto' })); }
        olist.appendChild(li);
      });
      outside.hidden = !(data.outside && data.outside.length);
    }
    var verses = root.querySelector('[data-ask-verses]');
    verses.textContent = '';
    (data.verses || []).forEach(function (v) {
      var q = el('blockquote');
      var cite = el('p');
      cite.appendChild(el('strong', v.ref));
      cite.appendChild(document.createTextNode(' '));
      cite.appendChild(el('span', v.ref_he, { lang: 'he', dir: 'rtl' }));
      q.appendChild(cite);
      q.appendChild(el('p', v.hebrew, { 'class': 'he', lang: 'he', dir: 'rtl' }));
      if (v.english) { q.appendChild(el('p', v.english)); }
      if (v.sefaria) { q.appendChild(el('a', t('ask_on_sefaria', 'On Sefaria'), { href: v.sefaria, target: '_blank', rel: 'noopener' })); }
      verses.appendChild(q);
    });
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    var q = input.value.trim();
    if (!q) { return; }
    status.textContent = t('ask_looking', 'Looking through our classes…');
    answer.hidden = true; none.hidden = true;
    post('/ask/query/', { q: q, captcha: root.hasAttribute('data-query-captcha') ? captcha('query') : '' })
      .then(function (data) {
        if (data.status === 429) { status.textContent = t('ask_slow_down', 'That is a lot of questions. Please try again in a while.'); return; }
        if (data.status !== 200) { status.textContent = t('ask_error', 'Something went wrong. Please try again.'); return; }
        status.textContent = '';
        show(data);
      })
      .catch(function () { status.textContent = t('ask_error', 'Something went wrong. Please try again.'); });
  });

  root.addEventListener('click', function (event) {
    if (event.target.closest('[data-ask-report]') && current && current.answer) {
      post('/ask/report/', { answer: current.answer }).then(function () {
        status.textContent = t('ask_reported', 'Thank you. Someone will look at this answer.');
      });
    }
    if (event.target.closest('[data-ask-teacher-open]') && current) {
      teacher.hidden = false;
      var signin = root.querySelector('[data-ask-teacher-signin]');
      // /ask/?q=… asks at once (a link someone shared); the page itself is the same
  var asked = new URLSearchParams(window.location.search).get('q');
  if (asked) {
    input.value = asked.slice(0, 500);
    form.dispatchEvent(new Event('submit', { cancelable: true }));
  }

  var tform = root.querySelector('[data-ask-teacher-form]');
      var ready = window.tsPrivate ? tsPrivate.whoami() : Promise.resolve(null);
      ready.then(function (who) {
        signin.hidden = !!who;
        tform.hidden = !who;
        if (who) { captcha('teacher'); }
      });
    }
  });

  // /ask/?q=… asks at once (a link someone shared); the page itself is the same
  var asked = new URLSearchParams(window.location.search).get('q');
  if (asked) {
    input.value = asked.slice(0, 500);
    form.dispatchEvent(new Event('submit', { cancelable: true }));
  }

  var tform = root.querySelector('[data-ask-teacher-form]');
  tform.addEventListener('submit', function (event) {
    event.preventDefault();
    if (!current || !window.tsPrivate) { return; }
    tsPrivate.post('/accounts/ask/teacher/', { question: current.question, captcha: captcha('teacher') })
      .then(function (data) {
        status.textContent = data && data.forwarded ?
          t('ask_sent', 'Sent. We will email you when a teacher answers it in a class.') :
          t('ask_error', 'Something went wrong. Please try again.');
        if (data && data.forwarded) { teacher.hidden = true; }
      });
  });
})();
