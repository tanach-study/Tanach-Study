/*
 * Flashcards and the "What did I learn" recap (spec 62).
 *
 * - Every [data-flashcard] button turns over on click, Enter or Space (it is a
 *   real button), showing its back; aria-pressed says which side is up.
 * - On a perek page, the [data-recap] section is hidden until progress.js says
 *   the learner just marked the perek learned (the "ts:learned" event).
 * - On the review page, each [data-review] perek posts "good" or "again" to
 *   /accounts/review/<unit>/ through tsPrivate, then says when it comes back.
 * The turn is a short fade that is skipped for prefers-reduced-motion (CSS).
 */
(function () {
  'use strict';

  function setUpCard(card) {
    var back = card.querySelector('[data-flashcard-back]');
    var hint = card.querySelector('[data-flashcard-hint]');
    back.hidden = true;
    if (hint) {
      hint.hidden = false;
    }
    card.addEventListener('click', function () {
      var turned = card.getAttribute('aria-pressed') !== 'true';
      card.setAttribute('aria-pressed', turned ? 'true' : 'false');
      card.classList.toggle('is-turned', turned);
      back.hidden = !turned;
      if (hint) {
        hint.hidden = turned;
      }
    });
  }

  function setUpRecap() {
    var recap = document.querySelector('[data-recap]');
    if (!recap) {
      return;
    }
    document.addEventListener('ts:learned', function () {
      recap.hidden = false;
      recap.focus({ preventScroll: true });
      recap.scrollIntoView({ block: 'nearest' });
    });
  }

  function setUpReview(box) {
    var unit = box.getAttribute('data-review');
    var done = box.querySelector('[data-review-done]');
    box.querySelectorAll('[data-review-answer]').forEach(function (button) {
      button.addEventListener('click', function () {
        var api = window.tsPrivate;
        if (!api) {
          return;
        }
        var result = button.getAttribute('data-review-answer');
        box.querySelectorAll('[data-review-answer]').forEach(function (b) { b.disabled = true; });
        api.post('/accounts/review/' + unit + '/', { result: result, day: api.localDay() })
          .then(function (answer) {
            if (!answer) {
              box.querySelectorAll('[data-review-answer]').forEach(function (b) { b.disabled = false; });
              return;
            }
            box.classList.add('is-done');
            done.textContent = answer.message;
            done.hidden = false;
            done.focus();
          });
      });
    });
  }

  function start() {
    document.querySelectorAll('[data-flashcard]').forEach(setUpCard);
    setUpRecap();
    document.querySelectorAll('[data-review]').forEach(setUpReview);
  }

  if (document.readyState === 'complete') {
    start();
  } else {
    document.addEventListener('DOMContentLoaded', start);
  }
}());
