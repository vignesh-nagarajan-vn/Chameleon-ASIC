// The colors of the page for what draws on a canvas. The values are in style.css, for the
// light and the dark theme. When the theme changes, everything on a canvas draws again.
const NAMES = ['paper', 'ink', 'muted', 'line', 'faint', 'band', 'grid', 'edge', 'hit', 'wash', 'bad', 'badwash'];
export const color = {};
const draws = new Set();
function read() {
  const style = getComputedStyle(document.documentElement);
  for (const name of NAMES) color[name] = style.getPropertyValue('--' + name).trim();
}
export const onTheme = draw => { draws.add(draw); };
read();
new MutationObserver(() => { read(); draws.forEach(draw => draw()); })
  .observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});
