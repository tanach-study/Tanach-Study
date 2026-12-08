/* Anonymous play counts (spec 60; on only with STATS_BEACON_ENABLED, D-36).
 *
 * When a recording starts playing, and again when 90% of it has been heard, the
 * page tells /stats/play/ the recording's id and nothing else: no user id, no
 * cookies (credentials: "omit"), nothing stored in the browser. The server
 * keeps only a count per recording per day.
 */
(function () {
  "use strict";
  var sent = {};
  var listened = {};

  function send(id, event, seconds) {
    var key = id + ":" + event;
    if (sent[key]) return;
    sent[key] = true;
    try {
      fetch("/stats/play/", {
        method: "POST",
        credentials: "omit",
        keepalive: true,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ recording_id: Number(id), event: event, seconds: Math.round(seconds || 0) }),
      }).catch(function () {});
    } catch (e) {
      /* counting must never break the player */
    }
  }

  function idOf(audio) {
    var id = audio.getAttribute("data-recording-id");
    return id && /^\d+$/.test(id) ? id : null;
  }

  document.addEventListener(
    "play",
    function (event) {
      var audio = event.target;
      if (!(audio instanceof HTMLMediaElement)) return;
      var id = idOf(audio);
      if (id) send(id, "play", 0);
    },
    true
  );

  document.addEventListener(
    "timeupdate",
    function (event) {
      var audio = event.target;
      if (!(audio instanceof HTMLMediaElement)) return;
      var id = idOf(audio);
      if (!id || !audio.duration || !isFinite(audio.duration)) return;
      listened[id] = Math.max(listened[id] || 0, audio.currentTime);
      if (audio.currentTime / audio.duration >= 0.9) send(id, "complete", listened[id]);
    },
    true
  );
})();
