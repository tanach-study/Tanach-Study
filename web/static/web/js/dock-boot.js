// Runs in <head>, before the page paints: with script on, the page's own <audio>
// players are hidden (dock.css) because dock.js replaces them with play buttons.
document.documentElement.classList.add('ts-dock-on');
