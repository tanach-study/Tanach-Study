/*
 * The "Start a schedule" form (/accounts/schedule/new/) and the daily email
 * form: fills in the learner's time zone, makes the "One sefer" card follow its dropdown, and
 * previews the first days and the finish date as the choices change.
 */
(function () {
  'use strict';

  // Every form that saves a time zone (schedule, daily email) gets the browser's
  Array.prototype.forEach.call(document.querySelectorAll('[data-timezone]'), function (input) {
    if (window.tsPrivate) {
      input.value = window.tsPrivate.timeZone();
    }
  });

  var form = document.querySelector('[data-schedule-form]');
  if (!form) {
    return;
  }
  // "One sefer" and "One masechet": a radio that takes its dropdown's value
  var picks = Array.prototype.slice.call(form.querySelectorAll('[data-pick]')).map(function (card) {
    return { radio: card.querySelector('input[type="radio"]'), select: card.querySelector('select') };
  });
  var preview = form.querySelector('[data-preview]');
  var finish = form.querySelector('[data-preview-finish]');
  var days = form.querySelector('[data-preview-days]');
  var pending = 0;

  function syncSefer() {
    picks.forEach(function (pick) {
      if (pick.radio && pick.select) {
        pick.radio.value = pick.select.value;
      }
    });
  }

  function chosen(name) {
    var input = form.querySelector('input[name="' + name + '"]:checked');
    return input ? input.value : '';
  }

  function render(data) {
    finish.textContent = data.total + ' ' + (data.unit_word || 'perakim') + ' · you would finish on ' + data.finish_label;
    days.textContent = '';
    data.days.forEach(function (day) {
      var li = document.createElement('li');
      var date = document.createElement('span');
      date.className = 'day-date';
      date.textContent = day.label;
      var steps = document.createElement('span');
      steps.className = 'day-steps';
      steps.textContent = day.perakim.map(function (p) { return p.label; }).join(' · ');
      li.appendChild(date);
      li.appendChild(steps);
      days.appendChild(li);
    });
    preview.hidden = false;
  }

  function update() {
    syncSefer();
    var start = form.querySelector('input[name="start_date"]').value;
    var track = chosen('track');
    if (!start || !track || track === 'sefer' || track === 'talmud') {
      return;
    }
    var ticket = ++pending;
    var query = '?track=' + encodeURIComponent(track) + '&start=' + start +
      '&per_day=' + (chosen('per_day') || '1');
    window.tsPrivate.get(form.getAttribute('data-preview-url') + query).then(function (data) {
      if (data && ticket === pending) {
        render(data);
      }
    });
  }

  picks.forEach(function (pick) {
    if (!pick.radio || !pick.select) {
      return;
    }
    pick.select.addEventListener('change', function () {
      pick.radio.checked = true;
      update();
    });
    pick.select.addEventListener('click', function () { pick.radio.checked = true; });
  });
  form.addEventListener('change', update);
  syncSefer();
  update();
})();
