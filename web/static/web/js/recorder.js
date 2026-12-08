/* Reading practice (spec 74): record with MediaRecorder, send, show the score.
 * The microphone is asked for only when Record is tapped. */
(function () {
  'use strict';
  var form = document.querySelector('[data-practice]');
  if (!form || !window.MediaRecorder || !navigator.mediaDevices) {
    var status0 = form && form.querySelector('[data-status]');
    if (status0) status0.textContent = 'This browser cannot record. Try Chrome, Safari or Firefox.';
    return;
  }
  var recordBtn = form.querySelector('[data-record]');
  var stopBtn = form.querySelector('[data-stop]');
  var sendBtn = form.querySelector('[data-send]');
  var preview = form.querySelector('[data-preview]');
  var status = form.querySelector('[data-status]');
  var result = document.querySelector('[data-result]');
  var maxBytes = parseInt(form.getAttribute('data-max-bytes'), 10) || 5000000;
  var recorder = null;
  var chunks = [];
  var blob = null;

  function say(text) { if (status) status.textContent = text; }

  function pickType() {
    var types = ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/mp4', 'audio/webm'];
    for (var i = 0; i < types.length; i++) {
      if (MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(types[i])) return types[i];
    }
    return '';
  }

  if (!recordBtn) return;
  recordBtn.addEventListener('click', function () {
    navigator.mediaDevices.getUserMedia({ audio: true }).then(function (stream) {
      var type = pickType();
      recorder = type ? new MediaRecorder(stream, { mimeType: type }) : new MediaRecorder(stream);
      chunks = [];
      recorder.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
      recorder.onstop = function () {
        stream.getTracks().forEach(function (t) { t.stop(); });
        blob = new Blob(chunks, { type: recorder.mimeType || 'audio/webm' });
        preview.src = URL.createObjectURL(blob);
        preview.hidden = false;
        sendBtn.hidden = blob.size > maxBytes;
        say(blob.size > maxBytes ? 'That was a long one! Try fewer pesukim.' : 'Listen back, then get your score.');
      };
      recorder.start();
      recordBtn.hidden = true;
      stopBtn.hidden = false;
      sendBtn.hidden = true;
      say('Recording… read slowly and clearly.');
    }).catch(function () {
      say('We could not use the microphone. Check that this site may use it.');
    });
  });

  stopBtn.addEventListener('click', function () {
    if (recorder && recorder.state !== 'inactive') recorder.stop();
    stopBtn.hidden = true;
    recordBtn.hidden = false;
    recordBtn.textContent = 'Record again';
  });

  function item(list, text) {
    var li = document.createElement('li');
    li.textContent = text;
    list.appendChild(li);
    return li;
  }

  form.addEventListener('submit', function (event) {
    event.preventDefault();
    if (!blob) return;
    var data = new FormData(form);
    data.append('sefer', form.getAttribute('data-sefer'));
    data.append('perek', form.getAttribute('data-perek'));
    var ext = (blob.type.indexOf('mp4') >= 0) ? 'm4a' : (blob.type.indexOf('ogg') >= 0 ? 'ogg' : 'webm');
    data.append('audio', blob, 'reading.' + ext);
    sendBtn.disabled = true;
    say('Listening to your reading…');
    fetch(form.action, {
      method: 'POST',
      body: data,
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': form.querySelector('[name=csrfmiddlewaretoken]').value }
    }).then(function (r) { return r.json(); }).then(function (answer) {
      sendBtn.disabled = false;
      if (answer.error) { say(answer.error); return; }
      say('');
      result.hidden = false;
      result.querySelector('[data-headline]').textContent = answer.headline;
      var good = result.querySelector('[data-good]');
      good.textContent = '';
      (answer.good || []).forEach(function (g) { item(good, g); });
      var words = result.querySelector('[data-words]');
      words.textContent = '';
      (answer.work_on || []).forEach(function (w) {
        var li = item(words, w.word);
        var tip = document.createElement('span');
        tip.className = 'muted small';
        tip.setAttribute('dir', 'ltr');
        tip.setAttribute('lang', 'en');
        tip.textContent = ' · ' + w.tip;
        li.appendChild(tip);
      });
      result.querySelector('[data-work]').hidden = !(answer.work_on || []).length;
      var badges = result.querySelector('[data-badges]');
      if (badges) {
        badges.textContent = (answer.badges || []).length ? 'New badge: ' + answer.badges.join(', ') + '!' : '';
        badges.hidden = !(answer.badges || []).length;
      }
      result.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }).catch(function () {
      sendBtn.disabled = false;
      say('Something went wrong. Please try again.');
    });
  });
})();
