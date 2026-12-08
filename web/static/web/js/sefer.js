/* The sefer page: tick the perakim a signed-in learner has learned. The page is
   the same for everyone (it is cached); nothing is requested unless someone is
   signed in (see private.js). */
(function () {
  'use strict';
  var api = window.tsPrivate;
  var links = document.querySelectorAll('[data-sefer-perakim] [data-recording-id]');
  if (!api || !links.length) { return; }
  var CHUNK = 100;
  var all = Array.prototype.slice.call(links);

  function ask(group) {
    var ids = group.map(function (a) { return a.getAttribute('data-recording-id'); });
    api.get('/accounts/progress/?recordings=' + ids.join(',')).then(function (data) {
      if (!data || !data.learned) { return; }
      group.forEach(function (a) {
        var learned = data.learned[a.getAttribute('data-recording-id')];
        if (learned && learned.times > 0) {
          a.classList.add('is-learned');
          var mark = a.querySelector('.perek-mark');
          if (mark) { mark.textContent = '✓ learned'; }
        }
      });
    });
  }

  for (var i = 0; i < all.length; i += CHUNK) { ask(all.slice(i, i + CHUNK)); }
})();
