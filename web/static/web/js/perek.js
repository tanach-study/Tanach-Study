/* The perek hub: tabs, one recording at a time, and ?part= (no requests, no cookies). */
(function () {
  'use strict';

  function each(list, fn) { Array.prototype.forEach.call(list, fn); }

  // Playing one recording pauses the others (they all stay on the page, so
  // choosing another part never cuts the audio off by hiding it)
  document.addEventListener('play', function (event) {
    each(document.querySelectorAll('.listen-rail audio'), function (audio) {
      if (audio !== event.target) { audio.pause(); }
    });
  }, true);

  // ?part=b marks that recording in the rail
  var wanted = new URLSearchParams(window.location.search).get('part');
  if (wanted) {
    var item = document.querySelector('[data-part-name="' + wanted.replace(/[^\w-]/g, '') + '"]');
    if (item) { item.classList.add('is-picked'); }
  }

  // Tabs: Read and Watch switch panels; Listen goes to the rail. Deep links
  // #read, #listen, #watch pick the tab. Arrow keys move between tabs.
  var list = document.querySelector('[data-hub-tabs]');
  if (!list) { return; }
  var tabs = Array.prototype.slice.call(list.querySelectorAll('[role="tab"]'));
  var panels = Array.prototype.slice.call(document.querySelectorAll('[data-hub-panel]'));

  function select(key, focus) {
    var tab = tabs.filter(function (t) { return t.getAttribute('aria-controls') === key; })[0];
    if (!tab) { return; }
    tabs.forEach(function (t) {
      var on = t === tab;
      t.setAttribute('aria-selected', on ? 'true' : 'false');
      t.setAttribute('tabindex', on ? '0' : '-1');
    });
    panels.forEach(function (panel) {
      if (panel.id === key) { panel.hidden = false; }
      else if (key !== 'listen') { panel.hidden = true; }
    });
    if (key === 'listen') {
      var rail = document.getElementById('listen');
      if (rail && rail.scrollIntoView) { rail.scrollIntoView({ block: 'start' }); }
    }
    if (focus) { tab.focus(); }
  }

  tabs.forEach(function (tab, index) {
    tab.addEventListener('click', function (event) {
      event.preventDefault();
      select(tab.getAttribute('aria-controls'), false);
      if (window.history && window.history.replaceState) {
        window.history.replaceState(null, '', '#' + tab.getAttribute('aria-controls'));
      }
    });
    tab.addEventListener('keydown', function (event) {
      var step = event.key === 'ArrowRight' ? 1 : event.key === 'ArrowLeft' ? -1 : 0;
      if (!step && event.key !== 'Home' && event.key !== 'End') { return; }
      event.preventDefault();
      var next = event.key === 'Home' ? 0 : event.key === 'End' ? tabs.length - 1 :
        (index + step + tabs.length) % tabs.length;
      select(tabs[next].getAttribute('aria-controls'), true);
    });
  });

  // With script, show the first tab's panel only (without it, all are shown)
  panels.forEach(function (panel, i) { panel.hidden = i !== 0; });
  var hash = window.location.hash.replace('#', '');
  if (hash) { select(hash, false); }
})();

// ?recording=12&at=760 opens that class at 12:40 (seconds): My notes' "Play
// from", a flashcard's and a quiz answer's "Listen from" / "Hear it explained"
(function () {
  'use strict';
  var query = new URLSearchParams(window.location.search);
  if (!query.get('recording') || !/^\d+$/.test(query.get('at') || '')) { return; }
  var seconds = Number(query.get('at'));
  var audio = document.querySelector('audio[data-recording-id="' + query.get('recording') + '"]');
  if (!audio) { return; }
  audio.preload = 'metadata';
  audio.addEventListener('loadedmetadata', function () { audio.currentTime = seconds; }, { once: true });
})();
