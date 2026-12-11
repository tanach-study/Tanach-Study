/*
 * Mark a perek learned, on the perek page.
 *
 * The page is the same for everyone (it is cached). For a signed-in learner
 * this script asks /accounts/progress/ how many times they learned this perek,
 * then shows the "Mark learned" pill ([data-learned data-recording-id]) with
 * the count. Nobody signed in: nothing happens and nothing is requested
 * (see private.js). Adapted from Jesse's progress.js (PR #278).
 */
(function () {
  'use strict';

  var api = window.tsPrivate;

  function shortDate(iso) {
    var parts = iso.split('-');
    var d = new Date(Number(parts[0]), Number(parts[1]) - 1, Number(parts[2]));
    return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }

  function showLearned(pill, learned) {
    var count = pill.querySelector('[data-learned-count]');
    var button = pill.querySelector('[data-learned-button]');
    if (learned && learned.times > 0) {
      count.textContent = 'Learned ' + learned.times + '×' +
        (learned.last ? ' · last ' + shortDate(learned.last) : '');
      button.textContent = 'Learned again';
      pill.classList.add('is-learned');
    } else {
      count.textContent = '';
      button.textContent = 'Mark learned';
      pill.classList.remove('is-learned');
    }
    pill.hidden = false;
  }

  function toast(pill, onUndo) {
    var old = document.querySelector('.learned-toast');
    if (old) {
      old.remove();
    }
    var box = document.createElement('div');
    box.className = 'learned-toast';
    box.setAttribute('role', 'status');
    box.textContent = 'Marked learned. ';
    var undo = document.createElement('button');
    undo.type = 'button';
    undo.textContent = 'Undo';
    undo.addEventListener('click', function () {
      box.remove();
      onUndo();
    });
    box.appendChild(undo);
    pill.appendChild(box);
    window.setTimeout(function () { box.remove(); }, 8000);
  }

  function setUp(pill, learned) {
    var id = Number(pill.getAttribute('data-recording-id'));
    var button = pill.querySelector('[data-learned-button]');
    showLearned(pill, learned);
    button.addEventListener('click', function () {
      button.disabled = true;
      api.post('/accounts/progress/learned/', { recording: id, day: api.localDay() })
        .then(function (result) {
          button.disabled = false;
          if (!result) {
            return;
          }
          showLearned(pill, result);
          toast(pill, function () {
            api.post('/accounts/progress/learned/undo/', { recording: id })
              .then(function (after) {
                if (after) {
                  showLearned(pill, after);
                }
              });
          });
        });
    });
  }

  function start() {
    if (!api || !api.maybeSignedIn()) {
      return;
    }
    var pills = Array.prototype.slice.call(
      document.querySelectorAll('[data-learned][data-recording-id]'));
    var ids = pills.map(function (p) { return p.getAttribute('data-recording-id'); });
    ids = ids.filter(function (id, i) { return id && ids.indexOf(id) === i; });
    if (!ids.length) {
      return;
    }
    api.get('/accounts/progress/?recordings=' + ids.join(',')).then(function (data) {
      if (!data) {
        return;
      }
      pills.forEach(function (pill) {
        setUp(pill, data.learned[pill.getAttribute('data-recording-id')]);
      });
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', start);
  } else {
    start();
  }
})();
