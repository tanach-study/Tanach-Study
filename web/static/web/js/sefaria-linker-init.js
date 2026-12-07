/* Sefaria Linker v3 on the pages with prose. Loaded (after linker.v3.js, both
   deferred, so in order) only when SEFARIA_LINKER_ENABLED is on.

   - popup-click: a click on a citation opens the text in a pop-up; it never
     takes the reader away from the page.
   - The text itself (the perek's Hebrew and English, the Mishna) is excluded: it
     is the text, not a page that cites it. So are the menu, the footer and the
     players. */
(function () {
  'use strict';
  if (!window.sefaria || typeof window.sefaria.link !== 'function') { return; }
  window.sefaria.link({
    mode: 'popup-click',
    contentLang: 'bilingual',
    interfaceLang: 'english',
    excludeFromLinking: '[data-text-viewer], nav, footer, .listen-rail audio, .hub-tabs, .linker-credit, [data-no-linker]',
    whitelistSelector: '.summary-card, .intro-body, .intro-summary, .further-synopsis, .teacher-bio, .rail-about, .outside-teachers'
  });
})();
