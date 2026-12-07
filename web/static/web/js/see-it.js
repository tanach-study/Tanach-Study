// The "See it" panel on a perek page: tap a picture to open it in a lightbox with its
// caption, pasuk and credit; previous/next, keyboard (Esc, arrows) and swipe work.
// Without JavaScript each thumbnail is a plain link to the picture itself, and its
// credit is already printed under it. The page is the same for every visitor, so
// nothing here is personal. #see-it-11 opens the first picture for pasuk 11.
(function () {
  var section = document.querySelector("[data-see-it]");
  if (!section) return;

  function t(key, vars) {
    var template = section.getAttribute("data-t-" + key) || "";
    Object.keys(vars || {}).forEach(function (name) {
      var value = String(vars[name]);
      template = template.replace("%(" + name + ")s", value);
      template = template.replace("{" + name + "}", value);
    });
    return template;
  }

  // A 3D model (spec 45): nothing is requested from Sketchfab until its poster is
  // tapped; then its viewer takes the poster's place.
  section.addEventListener("click", function (event) {
    var button = event.target instanceof Element ? event.target.closest("[data-see-it-3d-load]") : null;
    if (!button) return;
    var stage = button.closest("[data-see-it-3d]");
    var src = stage ? stage.getAttribute("data-see-it-3d") : "";
    if (!src || src.indexOf("https://sketchfab.com/models/") !== 0) return;
    var frame = document.createElement("iframe");
    frame.src = src;
    frame.title = stage.getAttribute("data-title") || t("3d") || "3D model";
    frame.setAttribute("allow", "autoplay; fullscreen; xr-spatial-tracking");
    frame.setAttribute("allowfullscreen", "");
    frame.setAttribute("referrerpolicy", "strict-origin-when-cross-origin");
    frame.className = "see-it-3d-frame";
    button.replaceWith(frame);
    frame.focus();
  });
  var dialog = section.querySelector("[data-see-it-dialog]");
  if (!dialog || typeof dialog.showModal !== "function") return;

  var links = Array.prototype.slice.call(section.querySelectorAll("[data-see-it-open]"));
  var img = dialog.querySelector("[data-see-it-img]");
  var detail = dialog.querySelector("[data-see-it-detail]");
  var count = dialog.querySelector("[data-see-it-count]");
  var prev = dialog.querySelector("[data-see-it-prev]");
  var next = dialog.querySelector("[data-see-it-next]");
  var current = -1;

  function show(index) {
    if (index < 0 || index >= links.length) return;
    current = index;
    var link = links[index];
    var thumb = link.querySelector("img");
    img.alt = thumb ? thumb.alt : "";
    img.src = link.href;
    var source = link.closest(".see-it-item").querySelector(".see-it-detail");
    detail.replaceChildren.apply(
      detail,
      Array.prototype.map.call(source.childNodes, function (node) {
        return node.cloneNode(true);
      })
    );
    count.textContent = t("of", { current: index + 1, total: links.length }) || (index + 1 + " of " + links.length);
    prev.disabled = index === 0;
    next.disabled = index === links.length - 1;
    dialog.setAttribute("aria-label", img.alt || t("picture") || "Picture");
    // Warm the neighbours so Next feels instant
    [index - 1, index + 1].forEach(function (i) {
      if (links[i]) new Image().src = links[i].href;
    });
    dialog.scrollTop = 0;
  }

  function open(index) {
    show(index);
    if (!dialog.open) {
      dialog.showModal();
      document.documentElement.classList.add("see-it-locked");
    }
  }

  links.forEach(function (link, index) {
    link.addEventListener("click", function (event) {
      if (event.metaKey || event.ctrlKey || event.shiftKey || event.button === 1) return;
      event.preventDefault();
      open(index);
    });
  });

  dialog.querySelector("[data-see-it-close]").addEventListener("click", function () {
    dialog.close();
  });
  prev.addEventListener("click", function () { show(current - 1); });
  next.addEventListener("click", function () { show(current + 1); });
  // A tap on the dark area behind the picture closes it
  dialog.addEventListener("click", function (event) {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener("close", function () {
    document.documentElement.classList.remove("see-it-locked");
    img.removeAttribute("src");
    current = -1;
  });
  dialog.addEventListener("keydown", function (event) {
    if (event.key === "ArrowLeft") { show(current - 1); event.preventDefault(); }
    if (event.key === "ArrowRight") { show(current + 1); event.preventDefault(); }
  });

  // Swipe sideways on the picture
  var startX = null;
  dialog.addEventListener("touchstart", function (event) {
    startX = event.touches.length === 1 ? event.touches[0].clientX : null;
  }, { passive: true });
  dialog.addEventListener("touchend", function (event) {
    if (startX === null) return;
    var dx = event.changedTouches[0].clientX - startX;
    startX = null;
    if (Math.abs(dx) > 60) show(current + (dx < 0 ? 1 : -1));
  }, { passive: true });

  // Deep link: #see-it-11 opens the first picture for pasuk 11
  function openVerse(verse) {
    for (var i = 0; i < links.length; i++) {
      var verses = (links[i].getAttribute("data-verses") || "").split(",");
      if (verses.indexOf(verse) !== -1) { open(i); return true; }
    }
    return false;
  }
  function fromHash() {
    var match = /^#see-it-(\d+)$/.exec(window.location.hash);
    if (match) openVerse(match[1]);
  }
  // The eye beside a pasuk (spec 42): open that pasuk's first picture
  document.addEventListener("click", function (event) {
    var eye = event.target instanceof Element ? event.target.closest("[data-see-it-verse]") : null;
    if (!eye || event.metaKey || event.ctrlKey || event.shiftKey) return;
    if (openVerse(eye.getAttribute("data-see-it-verse"))) event.preventDefault();
  });
  fromHash();
  window.addEventListener("hashchange", fromHash);
})();
