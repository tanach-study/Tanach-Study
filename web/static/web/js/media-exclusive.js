/*
 * One thing plays at a time on a page with a YouTube video: starting the video
 * pauses the class (in the player dock, or a page's own player when there is no
 * dock), and starting a class pauses the video.
 *
 * It speaks YouTube's embed message protocol (an iframe whose address has
 * enablejsapi=1), so no YouTube script is loaded. Messages are taken only from
 * YouTube's origin and only from the page's own video frames.
 *
 * Plain JavaScript that runs in the page (window.tsMediaExclusive) and under Node
 * for the tests in web/jstests/.
 */
(function (root, factory) {
  var api = factory();
  if (typeof module === 'object' && module.exports) {
    module.exports = api;
  } else {
    root.tsMediaExclusive = api;
    if (root.document) { api.start(root, root.document); }
  }
})(this, function () {
  'use strict';

  var ORIGINS = ['https://www.youtube.com', 'https://www.youtube-nocookie.com'];
  var PLAYING = 1;
  var BUFFERING = 3; // right after play is pressed, before the picture starts

  // The player state a message from a YouTube frame reports, or null.
  function playerState(origin, data) {
    if (ORIGINS.indexOf(origin) === -1) { return null; }
    var message = data;
    if (typeof data === 'string') {
      try { message = JSON.parse(data); } catch (e) { return null; }
    }
    if (!message || typeof message !== 'object') { return null; }
    if (message.event === 'onStateChange' && typeof message.info === 'number') {
      return message.info;
    }
    if (message.event === 'infoDelivery' && message.info && typeof message.info.playerState === 'number') {
      return message.info.playerState;
    }
    return null;
  }

  function command(func, args) {
    return JSON.stringify({ event: 'command', func: func, args: args || [] });
  }

  function start(win, doc) {
    var frames = Array.prototype.slice.call(doc.querySelectorAll('iframe[data-youtube]'));
    if (!frames.length) { return; }

    function send(frame, message) {
      if (frame.contentWindow) { frame.contentWindow.postMessage(message, '*'); }
    }

    // Ask each frame to report its state changes
    function listen(frame, index) {
      send(frame, JSON.stringify({ event: 'listening', id: index, channel: 'widget' }));
      send(frame, command('addEventListener', ['onStateChange']));
    }
    frames.forEach(function (frame, index) {
      frame.addEventListener('load', function () { listen(frame, index); });
      listen(frame, index);
    });

    function pauseVideos(except) {
      frames.forEach(function (frame) {
        if (frame !== except) { send(frame, command('pauseVideo')); }
      });
    }

    function pauseClasses() {
      var dock = doc.querySelector('[data-dock-audio]');
      var toggle = doc.querySelector('[data-dock-action="toggle"]');
      // The dock's own button, so the dock records the pause as it does for a press
      if (dock && !dock.paused && toggle) { toggle.click(); }
      Array.prototype.forEach.call(doc.querySelectorAll('audio'), function (audio) {
        if (audio !== dock && !audio.paused) { audio.pause(); }
      });
    }

    win.addEventListener('message', function (event) {
      var frame = null;
      frames.forEach(function (candidate) {
        if (candidate.contentWindow === event.source) { frame = candidate; }
      });
      var state = frame && playerState(event.origin, event.data);
      if (state !== PLAYING && state !== BUFFERING) { return; }
      pauseClasses();
      pauseVideos(frame);
    });

    // A media "play" event does not bubble, so listen while it is captured
    doc.addEventListener('play', function (event) {
      if (event.target && event.target.tagName === 'AUDIO') { pauseVideos(null); }
    }, true);
  }

  return { playerState: playerState, command: command, start: start, PLAYING: PLAYING, BUFFERING: BUFFERING };
});
