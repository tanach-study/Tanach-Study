/* The library: playing one recording pauses the others. Filters are a plain GET form. */
(function () {
  'use strict';
  document.addEventListener('play', function (event) {
    Array.prototype.forEach.call(document.querySelectorAll('[data-library] audio'), function (audio) {
      if (audio !== event.target) { audio.pause(); }
    });
  }, true);
})();
