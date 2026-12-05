import {api, download, el, notice, option, parsed} from './client.js';
import {frame, summary} from './presentation.js';

let active;
let result;
let current;
let selected;
let busy = false;

async function perform(action) {
  if (busy) {
    if (current) el('step').value = current.index;
    return;
  }
  busy = true;
  notice('');
  try { await action(); }
  catch (error) { notice(error.message, true); }
  finally { busy = false; }
}

async function catalog() {
  const data = await api('catalog');
  el('catalog').replaceChildren(option('', '封存目录'), ...data.map(row => option(row.id, `${row.name} · ${row.id.slice(0, 8)}`)));
  if (active && data.some(row => row.id === active.id)) el('catalog').value = active.id;
}

async function openGraph(document) {
  const nextResult = await api('solve', {id: document.id});
  const nextFrame = await api('replay', {id: document.id, step: nextResult.step_count});
  active = document;
  result = nextResult;
  current = nextFrame;
  selected = undefined;
  el('graph-input').value = JSON.stringify(active.graph, null, 2);
  for (const id of ['compare-result', 'target-result', 'parts', 'verify-result']) el(id).textContent = '';
  summary(active.graph, result);
  draw();
  await catalog();
}

async function seek(step) {
  current = await api('replay', {id: active.id, step});
  draw();
  await inspect();
}

function draw() {
  frame(active.graph, current, result.cut, selected, edge => perform(async () => {
    selected = edge;
    draw();
    await inspect();
    [...el('edges').querySelectorAll('button')].find(button => button.textContent === edge)?.focus();
  }));
  el('probe-result').textContent = selected ? `${selected} · 正在读取残量` : '尚未选择边。';
}

async function inspect() {
  if (!selected) return;
  const data = await api('edge', {id: active.id, step: current.index, edge: selected});
  el('probe-result').textContent = `${data.edge} · 正向剩余 ${data.arcs[0].remaining} · 可撤回 ${data.arcs[1].remaining}`;
}

function sourceSide() { return el('side').value.trim().split(/\s+/).filter(Boolean); }
function display(id, text) { el(id).textContent = text; }
function button(id, action, requiresGraph = true) {
  el(id).onclick = () => perform(() => {
    if (requiresGraph && !active) throw new Error('请先选择或导入容量图');
    return action();
  });
}

el('samples').onchange = () => perform(async () => {
  if (el('samples').value) await openGraph(await api('sample', {sample: el('samples').value}));
});
el('catalog').onchange = () => perform(async () => {
  if (!el('catalog').value) return;
  await openGraph(await api('document', {id: el('catalog').value}));
  el('samples').value = '';
});
el('step').onchange = () => perform(() => seek(Number(el('step').value)));
button('prev', () => seek(current.index - 1));
button('next', () => seek(current.index + 1));
button('solve', () => openGraph(active));
button('ingest', async () => {
  await openGraph(await api('graph', parsed('graph-input')));
  el('samples').value = '';
  notice('容量图已封存并求解。');
}, false);
button('compare', async () => {
  const data = await api('compare', {id: active.id, edits: parsed('edits')});
  const changes = data.changes.map(row => `${row.edge} · 容量 ${row.capacity_before} → ${row.capacity_after} · 流 ${row.flow_before} → ${row.flow_after} · ${row.cut_before ? '在割' : '割外'} → ${row.cut_after ? '在割' : '割外'}`);
  display('compare-result', [`最大流 ${data.value_before} → ${data.value_after}，差值 ${data.delta}`, ...changes].join('\n'));
  await catalog();
});
button('check-cut', async () => {
  const data = await api('cut', {id: active.id, source_side: sourceSide()});
  display('target-result', `割容量 ${data.capacity} · 出边 ${data.outgoing.join('、') || '无'} · 入边 ${data.incoming.join('、') || '无'}`);
});
button('target', async () => {
  const desired = el('goal').valueAsNumber;
  if (!Number.isInteger(desired)) throw new Error('请输入整数目标');
  const data = await api('target', {id: active.id, step: current.index, source_side: sourceSide(), requested: desired});
  const label = {reached: '已达到', impossible: '已证明不可达', open: '证据未决'};
  display('target-result', `${label[data.status]} · 下界 ${data.lower} · 上界 ${data.upper}`);
});
button('decompose', async () => {
  const data = await api('decompose', {id: active.id, flow: current.flow});
  const parts = [...data.paths.map(row => `路径 ${row.units} · ${row.edges.join(' → ')}`),
    ...data.cycles.map(row => `环流 ${row.units} · ${row.edges.join(' → ')}`)];
  display('parts', parts.length ? parts.join('\n') : '当前步的流量为零。');
});
button('export', async () => download(`fluxsluice-${active.id.slice(0, 8)}.json`, await api('certificate', {id: active.id})));
button('handoff', async () => {
  const document = await api('handoff', {id: active.id, breakpoint: current.index, source_side: sourceSide()});
  await download(`fluxsluice-handoff-${active.id.slice(0, 8)}-step${current.index}.json`, document);
});
button('verify', async () => {
  const data = await api('verify', parsed('certificate'));
  const interval = data.closed
    ? `界已夹紧 · ${data.lower}`
    : `区间未夹紧 · 下界 ${data.lower} ≤ 最大流 ≤ 上界 ${data.upper}`;
  const breakpoint = 'breakpoint' in data ? ` · 断点第 ${data.breakpoint} 步` : '';
  display('verify-result', `证书通过 · ${interval}${breakpoint} · 图地址 ${data.id}`);
  await catalog();
}, false);
button('resume', async () => {
  const data = await api('resume', parsed('certificate'));
  const reverse = data.continued_steps
    .flatMap(step => step.path).filter(arc => arc.direction === -1).map(arc => arc.edge);
  display('verify-result',
    `已从第 ${data.breakpoint} 步接续 · 新增 ${data.continued_step_count} 步 · 总步号至 ${data.step_count} · 输送量 ${data.value} · 撤流边 ${reverse.join('、') || '无'}`);
  await catalog();
}, false);

perform(async () => {
  const items = await api('samples');
  el('samples').replaceChildren(option('', '合成样例'), ...items.map(row => option(row.sample, row.name)));
  el('samples').value = items[0].sample;
  await openGraph(await api('sample', {sample: items[0].sample}));
});
