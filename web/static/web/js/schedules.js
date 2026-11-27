// The schedule pages: the list/calendar toggle, the calendar's months, and the
// dialogs. The pause and schedule forms cannot be saved until login exists.
(function () {
  document.querySelectorAll('[data-open]').forEach(function (button) {
    button.addEventListener('click', function () {
      document.getElementById(button.dataset.open).showModal();
    });
  });

  var toggle = document.querySelector('[data-toggle]');
  if (toggle) {
    var show = function (name) {
      toggle.querySelectorAll('button').forEach(function (b) {
        b.setAttribute('aria-pressed', b.dataset.v === name ? 'true' : 'false');
      });
      document.querySelectorAll('.view').forEach(function (v) {
        v.hidden = v.dataset.view !== name;
      });
    };
    toggle.querySelectorAll('button').forEach(function (b) {
      b.addEventListener('click', function () { show(b.dataset.v); });
    });
    show('calendar');
  }

  var months = Array.prototype.slice.call(document.querySelectorAll('.month'));
  if (months.length) {
    var home = Math.max(0, months.findIndex(function (m) { return m.hasAttribute('data-current'); }));
    var at = home;
    var title = document.querySelector('[data-month-title]');
    var render = function () {
      months.forEach(function (m, i) { m.hidden = i !== at; });
      title.textContent = months[at].dataset.title;
    };
    document.querySelectorAll('[data-month]').forEach(function (b) {
      b.addEventListener('click', function () {
        var step = Number(b.dataset.month);
        at = step === 0 ? home : Math.min(months.length - 1, Math.max(0, at + step));
        render();
      });
    });
    render();
  }
})();
