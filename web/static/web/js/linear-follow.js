/* J11b (spec 80): the linear English gloss of the word the טעמים playback is
 * on. Off until LINEAR_FOLLOW_ENABLED (needs licensed linear English, D-14, and
 * the word timings of spec 50, J11a).
 *
 * Contract with the word-timing player (spec 50): it dispatches
 *   document.dispatchEvent(new CustomEvent("ts:word", {detail: {verse: 3, word: 5}}))
 * as each word is highlighted (word = index in the verse, as in the linear data),
 * and {detail: null} when playback stops. This shows "<Hebrew word> · <gloss>"
 * from the page's own linear English (#linearText); nothing is fetched. */
(function () {
  "use strict";
  var box = document.querySelector("[data-linear-follow]");
  var linear = document.getElementById("linearText");
  if (!box || !linear) return;

  document.addEventListener("ts:word", function (event) {
    var detail = event.detail;
    if (!detail) {
      box.hidden = true;
      box.textContent = "";
      return;
    }
    var verse = linear.querySelector('.linear-verse[data-verse="' + Number(detail.verse) + '"]');
    var words = verse ? verse.querySelectorAll(".lw") : [];
    var word = words[Number(detail.word)];
    var gloss = word ? word.querySelector(".lw-en") : null;
    var hebrew = word ? word.querySelector(".lw-he") : null;
    if (!gloss || !gloss.textContent.trim()) {
      box.hidden = true;
      return;
    }
    box.textContent = "";
    var he = document.createElement("span");
    he.lang = "he";
    he.dir = "rtl";
    he.className = "he-text";
    he.textContent = hebrew ? hebrew.textContent : "";
    var en = document.createElement("span");
    en.lang = "en";
    en.textContent = " · " + gloss.textContent;
    box.appendChild(he);
    box.appendChild(en);
    box.hidden = false;
  });
})();
