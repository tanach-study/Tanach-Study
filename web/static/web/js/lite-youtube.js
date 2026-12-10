// Lite YouTube embeds: a thumbnail until the learner presses play, then the
// privacy-enhanced player (youtube-nocookie.com). No third-party script runs
// and nothing but the thumbnail is requested from Google before that click.
(function () {
  // The partial is included once per group; run once per page
  if (window.tsLiteYouTube) return;
  window.tsLiteYouTube = true;
  function play(figure) {
    var id = figure.getAttribute("data-youtube-id");
    if (!id || figure.querySelector("iframe")) return;
    var frame = document.createElement("iframe");
    frame.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(id) + "?autoplay=1&rel=0";
    frame.title = "YouTube video player";
    frame.allow = "accelerometer; autoplay; encrypted-media; picture-in-picture; fullscreen";
    frame.allowFullscreen = true;
    frame.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
    var link = figure.querySelector(".yt-lite-play");
    if (link) link.replaceWith(frame);
    else figure.prepend(frame);
  }
  document.addEventListener("click", function (event) {
    var link = event.target instanceof Element ? event.target.closest(".yt-lite-play") : null;
    if (!link) return;
    var figure = link.closest(".yt-lite");
    if (!figure) return;
    event.preventDefault();
    play(figure);
  });
})();
