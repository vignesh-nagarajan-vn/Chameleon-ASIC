// Loads the editor when a visitor comes near it, or at once for a link that
// carries a program. Until then the page has not fetched any of it.
const section = document.getElementById('try'), place = document.getElementById('editor');
let loading;

function load(link) {
  loading ??= new Promise((done, failed) => {
    const css = Object.assign(document.createElement('link'), {rel: 'stylesheet', href: 'editor.css'});
    css.onload = done;
    css.onerror = failed;
    document.head.append(css);
  }).then(() => import('./editor.js')).then(m => m.start(place));
  return loading.then(editor => link && editor.open(link)).catch(() => {
    loading = null;
    place.textContent = 'The editor did not load. Reload the page to try again.';
  });
}
function follow() {
  if (!location.hash.startsWith('#try=')) return;
  section.scrollIntoView();
  load(location.hash).then(() => section.scrollIntoView());
}
if (typeof Worker === 'undefined') section.hidden = true;
else {
  addEventListener('hashchange', follow);
  if (location.hash.startsWith('#try=')) follow();
  else {
    new IntersectionObserver(([entry], watch) => {
      if (!entry.isIntersecting) return;
      watch.disconnect();
      load();
    }, {rootMargin: '600px 0px'}).observe(section);
  }
}
