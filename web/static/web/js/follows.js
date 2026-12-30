/*
 * Follow a schedule, on /schedules/.
 *
 * The page is cached and the same for everyone, so each schedule's Follow
 * control ([data-follow="<schedule id>"]) starts as a link to sign in. For a
 * signed-in learner this script asks /accounts/schedules/following/ which
 * schedules they follow and turns each control into a Follow / Following
 * button that saves with one tap. Nobody signed in: nothing is requested and
 * the links stay (see private.js).
 */
(function () {
  'use strict';

  var api = window.tsPrivate;
  var controls = document.querySelectorAll('[data-follow]');
  if (!api || !controls.length) {
    return;
  }

  function show(button, following) {
    button.setAttribute('aria-pressed', following ? 'true' : 'false');
    button.textContent = following ? 'Following ✓' : 'Follow';
  }

  function setUp(control, following) {
    var id = control.getAttribute('data-follow');
    var button = document.createElement('button');
    button.type = 'button';
    button.className = 'btn';
    button.setAttribute('aria-label', 'Follow ' + control.getAttribute('data-follow-name'));
    show(button, following);
    button.addEventListener('click', function () {
      var want = button.getAttribute('aria-pressed') !== 'true';
      button.disabled = true;
      api.post('/accounts/schedules/follow/', { schedule: id, following: want })
        .then(function (result) {
          button.disabled = false;
          if (result) {
            show(button, result.following);
          }
        });
    });
    control.replaceChildren(button);
  }

  api.get('/accounts/schedules/following/').then(function (result) {
    if (!result) {
      return;
    }
    var followed = result.following || [];
    controls.forEach(function (control) {
      setUp(control, followed.indexOf(control.getAttribute('data-follow')) !== -1);
    });
  });
})();
