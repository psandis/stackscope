// Runs static/js/map.js against a small imitation of the page and checks what is shown.
// Usage: node map_behaviour.js path/to/map.js
const assert = require('assert');
const fs = require('fs');

const SETTINGS = { dimLine: 0.04, dimBox: 0.2, extraWidth: 1.5 };

function node(id, label) { return { dataset: { id, label }, style: {} }; }
function link(from, to) { return { dataset: { from, to, opacity: '1', width: '1.5' }, style: {} }; }
function opener(owner) { return { dataset: owner ? { for: owner } : {}, style: {} }; }

// a - b - c - d in a row, and a line from the frame of the project (which is not a box) to a.
function page() {
  const parts = { '.search': { value: '' }, '.isolate': { checked: false } };
  const lists = {
    '.node': [node('a', 'alpha src/a'), node('b', 'beta src/b'), node('c', 'gamma src/c'), node('d', 'delta src/d')],
    '.link': [link('a', 'b'), link('b', 'c'), link('c', 'd'), link('frame', 'a')],
    '.open': [opener('d'), opener('')],
  };
  const view = {
    id: 'top', dataset: {}, closest: () => view,
    querySelector: selector => parts[selector],
    querySelectorAll: selector => lists[selector] || [],
  };
  return { view, parts, nodes: lists['.node'], links: lists['.link'], openers: lists['.open'] };
}

const document = {
  documentElement: { addEventListener() {}, setAttribute() {} },
  querySelector() { return null; }, querySelectorAll() { return []; }, getElementById() { return null; },
};
const window = { scrollTo() {} };
const code = fs.readFileSync(process.argv[2], 'utf8');
const { refresh } = new Function('document', 'window', 'SETTINGS', code + '\nreturn { refresh };')(document, window, SETTINGS);

const shown = items => items.filter(item => item.style.display !== 'none').map(item => item.dataset.id || `${item.dataset.from}>${item.dataset.to}`);

{
  const p = page();
  refresh(p.view);
  assert.deepStrictEqual(shown(p.nodes), ['a', 'b', 'c', 'd'], 'everything is shown when nothing is asked');
  assert.deepStrictEqual(shown(p.links), ['a>b', 'b>c', 'c>d', 'frame>a']);
}
{
  const p = page();
  p.parts['.search'].value = 'BETA';
  refresh(p.view);
  assert.deepStrictEqual(shown(p.nodes), ['b'], 'a search keeps what matches, in any case');
  assert.deepStrictEqual(shown(p.links), [], 'a line needs both of its ends, and a line from the frame follows its box');
}
{
  const p = page();
  p.view.dataset.selected = 'b';
  refresh(p.view);
  assert.deepStrictEqual(shown(p.nodes), ['a', 'b', 'c', 'd'], 'a selection alone hides nothing');
  assert.strictEqual(p.nodes[3].style.opacity, SETTINGS.dimBox, 'what does not touch it is dimmed');
  assert.strictEqual(p.nodes[0].style.opacity, 1);
  assert.strictEqual(p.links[2].style.opacity, SETTINGS.dimLine);
  assert.strictEqual(p.links[0].style.strokeWidth, 1.5 + SETTINGS.extraWidth, 'its own lines are thicker');
}
{
  const p = page();
  p.view.dataset.selected = 'b';
  p.parts['.isolate'].checked = true;
  refresh(p.view);
  assert.deepStrictEqual(shown(p.nodes), ['a', 'b', 'c'], 'only the selection and its neighbours remain');
  assert.deepStrictEqual(shown(p.links), ['a>b', 'b>c', 'frame>a'], 'a line to a hidden box is hidden');
  assert.deepStrictEqual(shown(p.openers.map((item, index) => ({ ...item, dataset: { ...item.dataset, id: ['open-d', 'back'][index] } }))),
    ['back'], 'an open link goes with its box, and the back link stays');
}
{
  const p = page();
  p.view.dataset.selected = 'b';
  p.parts['.search'].value = 'gamma';
  p.parts['.isolate'].checked = true;
  refresh(p.view);
  assert.deepStrictEqual(shown(p.nodes), ['b', 'c'], 'the selection stays shown, and a search narrows the rest');
}
console.log('map.js behaves');
