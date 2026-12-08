/*
 * A quiz (spec 63): grade in the browser from #quiz-grading (the page is the
 * same for everyone), show each answer's explanation and "Hear it explained"
 * link, and for a signed-in learner save the answer through tsPrivate (the
 * server grades it again). "Put in order" uses up and down buttons, so it
 * works with the keyboard, on a phone, and right to left.
 */
(function () {
  'use strict';

  var data = document.getElementById('quiz-grading');
  var page = document.querySelector('[data-quiz]');
  if (!data || !page) { return; }
  var grading = {};
  JSON.parse(data.textContent).forEach(function (q) { grading[q.id] = q; });
  var answered = 0;
  var right = 0;
  var total = page.querySelectorAll('[data-question]').length;

  function same(a, b) {
    return a.length === b.length && a.every(function (v, i) { return v === b[i]; });
  }

  function save(id, given) {
    var api = window.tsPrivate;
    if (!api || !api.maybeSignedIn()) { return; }
    api.post('/accounts/quizzes/attempt/', { question: id, answer: given });
  }

  function finish(box, id, given) {
    var correct = same(given, grading[id].answer);
    box.classList.add(correct ? 'is-right' : 'is-wrong');
    box.querySelector('[data-result]').textContent = correct ? 'Right!' : 'Not quite.';
    box.querySelector('[data-feedback]').hidden = false;
    answered += 1;
    if (correct) { right += 1; }
    save(id, given);
    if (answered === total) {
      var done = page.querySelector('[data-done]');
      done.textContent = 'You got ' + right + ' of ' + total + '. Every answer links to the class that explains it.';
      done.hidden = false;
    }
  }

  function setUpChoices(box, id) {
    var buttons = box.querySelectorAll('[data-choice]');
    buttons.forEach(function (button) {
      button.addEventListener('click', function () {
        var chosen = Number(button.getAttribute('data-choice'));
        buttons.forEach(function (b) {
          b.disabled = true;
          if (grading[id].answer.indexOf(Number(b.getAttribute('data-choice'))) !== -1) {
            b.classList.add('is-answer');
          }
        });
        button.classList.add('is-chosen');
        button.setAttribute('aria-pressed', 'true');
        finish(box, id, [chosen]);
      });
    });
  }

  function setUpOrder(box, id) {
    var list = box.querySelector('[data-order]');
    var check = box.querySelector('[data-check]');
    check.hidden = false;
    list.querySelectorAll('[data-move]').forEach(function (m) { m.hidden = false; });
    list.addEventListener('click', function (event) {
      var button = event.target.closest('button');
      if (!button || button.disabled) { return; }
      var item = button.closest('li');
      if (button.hasAttribute('data-up') && item.previousElementSibling) {
        list.insertBefore(item, item.previousElementSibling);
      } else if (button.hasAttribute('data-down') && item.nextElementSibling) {
        list.insertBefore(item.nextElementSibling, item);
      } else {
        return;
      }
      button.focus();
    });
    check.addEventListener('click', function () {
      var given = Array.prototype.map.call(list.children, function (li) {
        return Number(li.getAttribute('data-index'));
      });
      check.disabled = true;
      list.querySelectorAll('button').forEach(function (b) { b.disabled = true; });
      finish(box, id, given);
    });
  }

  page.querySelectorAll('[data-question]').forEach(function (box) {
    var id = Number(box.getAttribute('data-question'));
    if (!grading[id]) { return; }
    box.querySelector('[data-feedback]').hidden = true;
    if (box.getAttribute('data-kind') === 'order') {
      setUpOrder(box, id);
    } else {
      setUpChoices(box, id);
    }
  });
}());
