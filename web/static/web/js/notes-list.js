/* My notes: show each note's time in the learner's own time zone (the server
   writes the ISO time; this only changes how it reads). */
(function () {
  'use strict';
  document.querySelectorAll('time[data-local-time]').forEach(function (node) {
    var when = new Date(node.getAttribute('datetime'));
    if (!isNaN(when.getTime())) {
      node.textContent = when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
    }
  });
})();
