import {api, download, el, notice, option, parsed} from './client.js';
import {frame, summary} from './presentation.js';

let active;
let result;
let current;
let selected;
let sampleCommitments = [];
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

async function openGraph(document, commitments = []) {
  const nextResult = await api('solve', {id: document.id});
  const nextFrame = await api('replay', {id: document.id, step: nextResult.step_count});
  active = document;
  result = nextResult;
  current = nextFrame;
  selected = undefined;
  sampleCommitments = commitments;
  el('graph-input').value = JSON.stringify(active.graph, null, 2);
  el('commitments').value = JSON.stringify(commitments, null, 2);
  for (const id of ['compare-result', 'target-result', 'parts', 'verify-result', 'bounded-result']) el(id).textContent = '';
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
  if (el('samples').value) {
    const sealed = await api('sample', {sample: el('samples').value});
    await openGraph(sealed, sealed.commitments ?? []);
  }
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
button('bounded-solve', async () => {
  const data = await api('bounded-solve', {id: active.id, commitments: parsed('commitments')});
  if (!data.feasible) {
    const c = data.conflict;
    display('bounded-result', [
      '承诺相互冲突，不存在可行流',
      `见证节点 ${c.witness_nodes.join('、')}（${c.orientation === 'internal' ? '内部守恒缺口' : c.orientation}）`,
      `入边 ${c.incoming.join('、') || '无'} 最低承诺和 ${c.incoming_minimum}`,
      `出边 ${c.outgoing.join('、') || '无'} 容量和 ${c.outgoing_capacity}`,
      `缺口 ${c.deficit}：${c.note}`,
    ].join('\n'));
    return;
  }
  const rows = data.bounds.map(row => {
    const flow = data.flow[row.edge];
    return `${row.edge} · 承诺 ${row.minimum} ≤ 流 ${flow} ≤ 容量 ${row.capacity}`;
  });
  display('bounded-result', [
    `承诺可行 · 最大净输送 ${data.value}`,
    `夹紧割源侧 ${data.source_side.join('、')}`,
    ...rows,
  ].join('\n'));
});
button('bounded-cert', async () => {
  const cert = await api('bounded-certificate', {id: active.id, commitments: parsed('commitments')});
  const name = cert.format.endsWith('conflict/1') ? 'conflict' : 'bounded';
  download(`fluxsluice-${name}-${active.id.slice(0, 8)}.json`, cert);
});
button('verify', async () => {
  const certificate = parsed('certificate');
  if (typeof certificate.format === 'string' && certificate.format.startsWith('fluxsluice-bounded')) {
    const data = await api('bounded-verify', certificate);
    display('verify-result', data.feasible
      ? `承诺证书通过 · 最大净输送 ${data.value} · 图地址 ${data.id}`
      : `冲突证书通过 · 见证缺口 ${data.conflict.deficit} · 图地址 ${data.id}`);
  } else {
    const data = await api('verify', certificate);
    display('verify-result', `证书通过 · 最优流 ${data.value} · 图地址 ${data.id}`);
  }
  await catalog();
}, false);

perform(async () => {
  const items = await api('samples');
  el('samples').replaceChildren(option('', '合成样例'), ...items.map(row => option(row.sample, row.name)));
  el('samples').value = items[0].sample;
  await openGraph(await api('sample', {sample: items[0].sample}));
});
