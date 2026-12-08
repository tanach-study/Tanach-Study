/*
 * The Follow button of a featured schedule ([data-follow="<schedule id>"]).
 *
 * The page is the same for everyone (it is cached). For a signed-in learner
 * this asks /accounts/schedules/following/ (through tsPrivate, which makes no
 * request at all for a visitor) and shows "Following"; a tap follows or
 * unfollows. A visitor who taps Follow is sent to sign in, and comes back.
 */
(function () {
  'use strict';

  var api = window.tsPrivate;

  function each(nodeList, callback) {
    Array.prototype.forEach.call(nodeList, callback);
  }

  function show(following) {
    each(document.querySelectorAll('[data-follow]'), function (box) {
      var id = box.getAttribute('data-follow');
      var on = following.indexOf(id) !== -1;
      var button = box.querySelector('[data-follow-button]');
      var state = box.querySelector('[data-follow-state]');
      var signin = box.querySelector('[data-follow-signin]');
      box.setAttribute('data-following', on ? '1' : '0');
      if (button) {
        button.textContent = on
          ? ((window.tsT && tsT('unfollow')) || 'Unfollow')
          : ((window.tsT && tsT('follow')) || 'Follow');
        button.classList.toggle('following', on);
        button.setAttribute('aria-pressed', on ? 'true' : 'false');
      }
      if (state) {
        state.hidden = !on;
      }
      if (signin) {
        signin.hidden = true;
      }
    });
  }

  function signIn() {
    var next = window.location.pathname;
    window.location.href = '/accounts/login/?next=' + encodeURIComponent(next);
  }

  document.addEventListener('click', function (event) {
    var button = event.target.closest('[data-follow-button]');
    if (!button) {
      return;
    }
    var box = button.closest('[data-follow]');
    var id = box.getAttribute('data-follow');
    var verb = box.getAttribute('data-following') === '1' ? 'unfollow' : 'follow';
    if (!api) {
      signIn();
      return;
    }
    api.whoami().then(function (me) {
      if (!me) {
        signIn();
        return null;
      }
      button.disabled = true;
      return api.post('/accounts/schedules/' + id + '/' + verb + '/', {}).then(function (data) {
        button.disabled = false;
        if (data && data.following) {
          show(data.following);
        }
      });
    });
  });

  document.addEventListener('DOMContentLoaded', function () {
    if (!api) {
      return;
    }
    api.get('/accounts/schedules/following/').then(function (data) {
      if (data && data.following) {
        show(data.following);
      }
    });
  });
})();
