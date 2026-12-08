/*
 * Games (spec 77): who said it, put in order, and a two-minute speed round,
 * from published quiz questions in #game-data. One question at a time; the
 * best score is kept on this device (localStorage) and, for a signed-in
 * player, each answer also goes to /accounts/quizzes/attempt/ (graded there).
 * Choices are buttons and the order uses up and down buttons, so every game
 * works with the keyboard, on a phone and right to left.
 */
(function () {
  'use strict';

  var page = document.querySelector('[data-game]');
  var data = document.getElementById('game-data');
  if (!page || !data) { return; }
  var questions = JSON.parse(data.textContent);
  var seconds = Number(page.getAttribute('data-seconds')) || 0;
  var storeKey = 'ts-games:' + page.getAttribute('data-game') + ':' + page.getAttribute('data-scope');
  var board = page.querySelector('[data-board]');
  var start = page.querySelector('[data-start]');
  var $ = function (name) { return page.querySelector('[data-' + name + ']'); };
  var deck = [];
  var at = 0;
  var score = 0;
  var played = 0;
  var timer = null;
  var left = 0;

  function best() {
    try { return Number(window.localStorage.getItem(storeKey)) || 0; } catch (e) { return 0; }
  }
  function keepBest() {
    try { if (score > best()) { window.localStorage.setItem(storeKey, String(score)); } } catch (e) { /* private mode */ }
  }
  function shuffle(list) {
    var a = list.slice();
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1));
      var t = a[i]; a[i] = a[j]; a[j] = t;
    }
    return a;
  }
  function same(a, b) {
    return a.length === b.length && a.every(function (v, i) { return v === b[i]; });
  }
  function save(id, given) {
    var api = window.tsPrivate;
    if (api && api.maybeSignedIn()) { api.post('/accounts/quizzes/attempt/', { question: id, answer: given }); }
  }
  function showScore() {
    $('score').textContent = 'Score: ' + score;
    $('progress').textContent = seconds ? '' : (at + 1) + ' / ' + deck.length;
  }

  function answer(q, given) {
    var right = same(given, q.answer);
    played += 1;
    if (right) { score += 1; }
    save(q.id, given);
    showScore();
    if (seconds) { next(); return; }
    $('result').textContent = right ? 'Right!' : 'Not quite.';
    $('explanation').textContent = q.explanation || '';
    var listen = $('listen');
    listen.hidden = !q.listen_url;
    if (q.listen_url) {
      listen.href = q.listen_url;
      listen.textContent = '\u25B6 Hear it explained: ' + q.listen_label;
    }
    $('feedback').hidden = false;
    $('next').focus();
  }

  function render() {
    var q = deck[at];
    var card = $('card');
    card.setAttribute('dir', q.he ? 'rtl' : 'auto');
    card.setAttribute('lang', q.he ? 'he' : 'en');
    $('where').textContent = q.where;
    $('prompt').textContent = q.prompt;
    $('feedback').hidden = true;
    var choices = $('choices');
    var order = $('order');
    var check = $('check');
    choices.textContent = '';
    order.textContent = '';
    if (q.kind === 'order') {
      choices.hidden = true; order.hidden = false; check.hidden = false; check.disabled = false;
      q.shown.forEach(function (c) {
        var li = document.createElement('li');
        li.setAttribute('data-index', c[0]);
        var text = document.createElement('span'); text.textContent = c[1]; text.dir = 'auto';
        var moves = document.createElement('span'); moves.className = 'quiz-move';
        [['\u2191', 'Move up', -1], ['\u2193', 'Move down', 1]].forEach(function (m) {
          var b = document.createElement('button');
          b.type = 'button'; b.textContent = m[0]; b.setAttribute('aria-label', m[1]);
          b.addEventListener('click', function () {
            var other = m[2] < 0 ? li.previousElementSibling : li.nextElementSibling;
            if (!other) { return; }
            if (m[2] < 0) { order.insertBefore(li, other); } else { order.insertBefore(other, li); }
            b.focus();
          });
          moves.appendChild(b);
        });
        li.appendChild(text); li.appendChild(moves); order.appendChild(li);
      });
      check.onclick = function () {
        check.disabled = true;
        order.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
        answer(q, Array.prototype.map.call(order.children, function (li) { return Number(li.getAttribute('data-index')); }));
      };
      order.querySelector('button').focus();
    } else {
      choices.hidden = false; order.hidden = true; check.hidden = true;
      shuffle(q.shown).forEach(function (c) {
        var b = document.createElement('button');
        b.type = 'button'; b.textContent = c[1]; b.dir = 'auto';
        b.setAttribute('data-index', c[0]);
        b.addEventListener('click', function () {
          choices.querySelectorAll('button').forEach(function (x) {
            x.disabled = true;
            if (Number(x.getAttribute('data-index')) === q.answer[0]) { x.classList.add('is-answer'); }
          });
          b.classList.add('is-chosen');
          answer(q, [c[0]]);
        });
        choices.appendChild(b);
      });
      choices.querySelector('button').focus();
    }
    showScore();
  }

  function finish() {
    window.clearInterval(timer);
    board.hidden = true;
    keepBest();
    var done = $('done');
    done.textContent = 'You got ' + score + ' of ' + played + '. Best on this device: ' + best() + '.';
    done.hidden = false;
    done.focus();
    start.hidden = false;
    $('go').textContent = 'Play again';
  }

  function next() {
    at += 1;
    if (at >= deck.length) { finish(); return; }
    render();
  }

  function go() {
    deck = shuffle(questions);
    at = 0; score = 0; played = 0;
    $('done').hidden = true;
    start.hidden = true;
    board.hidden = false;
    if (seconds) {
      left = seconds;
      var clock = $('timer');
      clock.hidden = false;
      clock.textContent = left + 's';
      timer = window.setInterval(function () {
        left -= 1;
        clock.textContent = left + 's';
        if (left <= 0) { finish(); }
      }, 1000);
    }
    render();
  }

  $('next').addEventListener('click', next);
  $('go').addEventListener('click', go);
  start.hidden = false;
  if (best()) { $('best').textContent = 'Best on this device: ' + best(); }
}());
