/* Playlists (spec 58): drag to reorder (the ↑ ↓ buttons work without script),
   and confirm before deleting. Sends only the new order, with the CSRF token. */
(function () {
  'use strict';

  Array.prototype.forEach.call(document.querySelectorAll('[data-confirm]'), function (button) {
    button.addEventListener('click', function (event) {
      if (!window.confirm(button.getAttribute('data-confirm'))) { event.preventDefault(); }
    });
  });

  var list = document.querySelector('[data-playlist-items]');
  if (!list) { return; }
  var url = list.getAttribute('data-reorder-url');
  var dragged = null;

  function csrf() {
    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function save() {
    var ids = Array.prototype.map.call(list.querySelectorAll('[data-item-id]'), function (li) {
      return parseInt(li.getAttribute('data-item-id'), 10);
    });
    fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrf() },
      body: JSON.stringify({ items: ids })
    }).then(function (response) {
      // The buttons and "not in the feed yet" marks follow the new order
      window.location.reload();
      return response;
    });
  }

  list.addEventListener('dragstart', function (event) {
    dragged = event.target.closest('[data-item-id]');
    if (dragged) { dragged.classList.add('is-dragging'); event.dataTransfer.effectAllowed = 'move'; }
  });
  list.addEventListener('dragover', function (event) {
    if (!dragged) { return; }
    event.preventDefault();
    var over = event.target.closest('[data-item-id]');
    if (!over || over === dragged) { return; }
    var box = over.getBoundingClientRect();
    var after = event.clientY > box.top + box.height / 2;
    list.insertBefore(dragged, after ? over.nextSibling : over);
  });
  list.addEventListener('dragend', function () {
    if (!dragged) { return; }
    dragged.classList.remove('is-dragging');
    dragged = null;
    save();
  });
})();
