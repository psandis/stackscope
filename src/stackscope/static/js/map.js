// The project map in a browser: open a folder, search by name, select a box and see what touches it.
// The map renderer writes SETTINGS in front of this file, from config/map.json.
const root = document.documentElement;

function ownView(element) {
  return element.closest('.view') || document.querySelector('.view:not([display="none"])');
}

// A box and every box that shares a line with it.
function neighbours(view, id) {
  const near = new Set([id]);
  view.querySelectorAll('.link').forEach(line => {
    if (line.dataset.from === id) near.add(line.dataset.to);
    if (line.dataset.to === id) near.add(line.dataset.from);
  });
  return near;
}

// What is shown follows from three things: the words in the search box, the selected box, and whether
// the view shows only the selection. Nothing is moved; what is not shown is hidden or dimmed.
function refresh(view) {
  const selected = view.dataset.selected || '';
  const query = view.querySelector('.search').value.trim().toLowerCase();
  const isolate = view.querySelector('.isolate').checked;
  const near = selected ? neighbours(view, selected) : null;
  const present = new Set(), shown = new Set();

  view.querySelectorAll('.node').forEach(node => {
    const id = node.dataset.id;
    let visible = !query || node.dataset.label.includes(query) || id === selected;
    if (visible && isolate && near) visible = near.has(id);
    present.add(id);
    if (visible) shown.add(id);
    node.style.display = visible ? '' : 'none';
    node.style.opacity = near && !isolate && !near.has(id) ? SETTINGS.dimBox : 1;
  });
  view.querySelectorAll('.open').forEach(link => {
    link.style.display = !link.dataset.for || shown.has(link.dataset.for) ? '' : 'none';
  });
  // A line to something that is not a box, such as the frame of the project, follows its other end.
  const visibleEnd = id => !present.has(id) || shown.has(id);
  view.querySelectorAll('.link').forEach(line => {
    const own = !selected || line.dataset.from === selected || line.dataset.to === selected;
    line.style.display = visibleEnd(line.dataset.from) && visibleEnd(line.dataset.to) ? '' : 'none';
    line.style.opacity = own ? 1 : SETTINGS.dimLine;
    line.style.strokeOpacity = selected && own ? 1 : line.dataset.opacity;
    line.style.strokeWidth = selected && own ? Number(line.dataset.width) + SETTINGS.extraWidth : line.dataset.width;
  });
}

function reset(view) {
  view.querySelector('.search').value = '';
  view.dataset.selected = '';
  refresh(view);
}

function open(name) {
  document.querySelectorAll('.view').forEach(view => view.setAttribute('display', view.id === name ? 'inline' : 'none'));
  const view = document.getElementById(name);
  root.setAttribute('width', view.dataset.width);
  root.setAttribute('height', view.dataset.height);
  root.setAttribute('viewBox', '0 0 ' + view.dataset.width + ' ' + view.dataset.height);
  refresh(view);
  window.scrollTo(0, 0);
}

['input', 'change'].forEach(name => root.addEventListener(name, event => {
  const view = ownView(event.target);
  if (view) refresh(view);
}));

root.addEventListener('click', event => {
  const view = ownView(event.target);
  if (!view) return;
  if (event.target.closest('.clear')) { reset(view); return; }
  if (event.target.closest('.toolbar')) return;
  const link = event.target.closest('.open');
  if (link) { open(link.dataset.view); return; }
  const node = event.target.closest('.node');
  view.dataset.selected = node && view.dataset.selected !== node.dataset.id ? node.dataset.id : '';
  refresh(view);
});
