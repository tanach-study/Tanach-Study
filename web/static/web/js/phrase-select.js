/* Select a phrase in the Hebrew text of a perek and a "Find in Tanach" button
   appears; it opens /search/phrase/. Nothing is sent until the button is used.
   Without JavaScript the search box does the same job. */
(function () {
  'use strict';
  var area = document.querySelector('[data-text-viewer]');
  if (!area) { return; }
  var button = null;

  function hide() {
    if (button && button.parentNode) { button.parentNode.removeChild(button); }
    button = null;
  }

  function hebrewOnly(text) {
    // keep letters, points and spaces; maqaf and sof pasuk read as spaces
    return text.replace(/[\u05be\u05c0\u05c3]/g, ' ')
      .replace(/[^\u05d0-\u05ea\u0591-\u05bd\u05bf\u05c1\u05c2\u05c4-\u05c7 \n]/g, ' ')
      .replace(/\s+/g, ' ').trim();
  }

  function show() {
    hide();
    var selection = window.getSelection();
    if (!selection || selection.isCollapsed || selection.rangeCount === 0) { return; }
    var range = selection.getRangeAt(0);
    var holder = range.commonAncestorContainer;
    if (holder.nodeType === 3) { holder = holder.parentNode; }
    if (!holder || !area.contains(holder) || !holder.closest('[data-language-variant]')) { return; }
    var phrase = hebrewOnly(selection.toString());
    if (phrase.length < 4) { return; }
    var box = range.getBoundingClientRect();
    button = document.createElement('button');
    button.type = 'button';
    button.className = 'phrase-find';
    button.textContent = (window.tsT && tsT('find_in_tanach')) || 'Find in Tanach';
    button.style.top = (window.scrollY + box.bottom + 8) + 'px';
    button.style.left = Math.max(8, window.scrollX + box.left) + 'px';
    button.addEventListener('mousedown', function (event) { event.preventDefault(); });
    button.addEventListener('click', function () {
      var search = (window.tsT && tsT('phrase_search_url')) || '/search/phrase/';
      window.location.href = search + (search.indexOf('?') >= 0 ? '&' : '?') + 'q=' + encodeURIComponent(phrase);
    });
    document.body.appendChild(button);
  }

  document.addEventListener('mouseup', function () { window.setTimeout(show, 0); });
  document.addEventListener('keyup', function (event) {
    if (event.key === 'Escape') { hide(); } else if (event.shiftKey) { show(); }
  });
  document.addEventListener('scroll', hide, { passive: true });
})();
