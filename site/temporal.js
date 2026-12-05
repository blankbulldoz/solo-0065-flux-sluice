import {api, download, el} from './client.js';

const $ = id => document.getElementById(id);
const ROW_LIMIT = 400;
let examples = [];
let lastReport = null;
let busy = false;

function note(text, error = false) {
  const node = $('temporal-notice');
  node.dataset.error = String(error);
  node.textContent = text;
}

function postJSON(route, payload) {
  return api(route, payload);
}

function fillExamples() {
  const select = $('temporal-examples');
  select.replaceChildren();
  for (const item of examples) {
    const option = document.createElement('option');
    option.value = item.key;
    option.textContent = item.title;
    select.appendChild(option);
  }
  fillVariants();
}

function fillVariants() {
  const key = $('temporal-examples').value;
  const meta = examples.find(item => item.key === key);
  const select = $('temporal-variant');
  select.replaceChildren();
  const variants = meta?.variants ?? [];
  if (!variants.length) {
    const option = document.createElement('option');
    option.value = '';
    option.textContent = '（无变体）';
    select.appendChild(option);
    select.disabled = true;
  } else {
    select.disabled = false;
    for (const variant of variants) {
      const option = document.createElement('option');
      option.value = variant;
      option.textContent = variant;
      select.appendChild(option);
    }
    const preferred = meta.default_variant || variants[0];
    if (preferred) select.value = preferred;
  }
}

async function loadExample(autoSolve = true) {
  const key = $('temporal-examples').value;
  const variant = $('temporal-variant').value || null;
  const data = await postJSON('temporal-example', {key, variant});
  $('temporal-input').value = JSON.stringify(data.plan, null, 2);
  note(`已装载「${examples.find(e => e.key === key)?.title ?? key}」${data.variant ? `（变体 ${data.variant}）` : ''}。`);
  if (autoSolve) await solve();
}

function parsePlan() {
  let doc;
  try {
    doc = JSON.parse($('temporal-input').value);
  } catch {
    throw new Error('时段计划不是有效 JSON');
  }
  if (typeof doc !== 'object' || doc === null) throw new Error('时段计划须为 JSON 对象');
  return doc;
}

function renderRows(report) {
  const plan = report.plan;
  const body = $('temporal-rows');
  body.replaceChildren();
  let total = 0;
  let rendered = 0;
  const fragment = document.createDocumentFragment();
  for (const edge of plan.edges) {
    for (const shift of edge.schedule) {
      total += 1;
      if (rendered >= ROW_LIMIT) continue;
      rendered += 1;
      const flow = report.flow_schedule[edge.id]?.[String(shift.time)] ?? 0;
      const arrival = shift.time + edge.transit;
      const outside = arrival > plan.deadline;
      const sinkOut = edge.tail === plan.sink;
      const tr = document.createElement('tr');
      if (arrival === plan.deadline && flow > 0) tr.classList.add('deadline-row');
      if (outside || sinkOut) tr.classList.add('muted-row');
      const check = outside ? '截止后不计' : sinkOut ? '汇点发出忽略'
        : flow > shift.capacity ? '超容量!' : '容量内';
      const cells = [edge.id, `${edge.tail} → ${edge.head}`, String(shift.time),
        String(edge.transit), String(arrival), String(shift.capacity), String(flow), check];
      for (const value of cells) {
        const td = document.createElement('td');
        td.textContent = value;
        tr.appendChild(td);
      }
      fragment.appendChild(tr);
    }
  }
  body.appendChild(fragment);
  $('temporal-row-note').textContent = total > rendered
    ? `共 ${total} 个班次，表中仅显示前 ${rendered} 行；完整逐班次流量见下载的证书。`
    : `共 ${total} 个班次，逐行可与 flow_schedule 核对；高亮行为恰在截止时刻到达且实发的末班班次。`;
}

function renderInventory(report) {
  const body = $('temporal-inventory');
  body.replaceChildren();
  if (!report.inventory_intervals.length) {
    body.innerHTML = '<tr><td colspan="4">无正库存等待区间（货物均同刻转发或直达）。</td></tr>';
  } else {
    for (const item of report.inventory_intervals) {
      const tr = document.createElement('tr');
      for (const value of [item.node, item.start, item.end, item.amount]) {
        const td = document.createElement('td');
        td.textContent = String(value);
        tr.appendChild(td);
      }
      body.appendChild(tr);
    }
  }
  if (report.inventory_timeline) {
    const lines = [];
    for (const [node, series] of Object.entries(report.inventory_timeline)) {
      lines.push(`${node}: ` + series.map(p => `t${p.time}=${p.stock}`).join('  '));
    }
    $('temporal-timeline').textContent = '逐时刻库存（密集计划）\n' + lines.join('\n');
  } else {
    $('temporal-timeline').textContent =
      `稀疏计划 deadline=${report.deadline}：只报告合并后的等待区间与库存段，不展开全部 ${report.deadline + 1} 个时刻。`;
  }
}

function renderWitnesses(report) {
  const deadline = report.deadline_arrivals.map(r =>
    `末班到期 ${r.edge}: 发运 t=${r.departure} + 耗时 ${r.transit} = 到达 t=${r.arrival}，实发 ${r.flow}/${r.capacity}`);
  const gaps = report.empty_window_crossings.slice(0, 8).map(g =>
    `跨越空窗 ${g.node}: 库存 ${g.amount} 件 持于 [${g.start}, ${g.end})，含 ${g.empty_moments} 个无事件时刻（容量 ${g.capacity ?? '无限'}）`);
  const deliveries = Object.entries(report.deliveries_by_time)
    .map(([t, x]) => `t=${t}: ${x}`).join('，');
  const outside = report.outside_deadline_shifts.map(s =>
    `截止后班次 ${s.edge}@${s.departure} 到达 ${s.arrival}（容量 ${s.capacity}，流量 0）`);
  $('temporal-witnesses').textContent = [
    `送达时刻分布：${deliveries || '无'}`,
    ...deadline,
    ...gaps,
    ...outside,
  ].join('\n') || '—';
}

function renderProof(report, verification) {
  const proof = report.proof;
  $('temporal-value').textContent = String(report.delivered);
  $('temporal-profile').textContent =
    `${report.profile === 'dense' ? '密集' : '稀疏'} · 截止 ${report.deadline} · 供给 ${report.supply}`;
  $('temporal-cut').textContent = String(proof.cut_capacity);
  $('temporal-shifts').textContent = String(report.nonzero_shifts);
  $('temporal-expanded').textContent =
    `展开 ${proof.expanded_nodes} 节点 / ${proof.expanded_arcs} 弧`;
  const verifyNode = $('temporal-verify');
  if (verification?.valid) {
    verifyNode.textContent = '通过';
    verifyNode.style.color = '';
    $('temporal-verify-note').textContent =
      `送达 ${verification.delivered} = 割 ${verification.cut_capacity}，源供给使用 ${verification.supply_used}`;
  } else {
    verifyNode.textContent = '未核验';
    $('temporal-verify-note').textContent = verification?.error || '请重新求解';
  }
  $('temporal-proof').textContent = JSON.stringify({
    method: proof.method,
    value: proof.value,
    cut_capacity: proof.cut_capacity,
    source_side_size: proof.source_side.length,
    source_side: proof.source_side,
    cut: proof.cut,
  }, null, 2);
  $('temporal-download').disabled = false;
}

async function solve() {
  if (busy) return;
  busy = true;
  const button = $('temporal-solve');
  button.disabled = true;
  try {
    const doc = parsePlan();
    note('正在构造时间展开网络并求整数最大流…');
    const report = await postJSON('temporal-solve', doc);
    lastReport = report;
    renderRows(report);
    renderInventory(report);
    renderWitnesses(report);
    let verification = null;
    try {
      verification = await postJSON('temporal-verify', report);
    } catch (error) {
      verification = {valid: false, error: error.message};
    }
    renderProof(report, verification);
    note(`求解完成：截止 ${report.deadline} 前送达 ${report.delivered} 件，最优割 ${report.proof.cut_capacity}，证书核验${verification?.valid ? '通过' : '未通过'}。`);
  } catch (error) {
    note(error.message, true);
    $('temporal-value').textContent = '—';
    $('temporal-verify').textContent = '失败';
    $('temporal-verify-note').textContent = error.message;
  } finally {
    busy = false;
    button.disabled = false;
  }
}

function init() {
  $('temporal-examples').onchange = fillVariants;
  $('temporal-load').onclick = () => {
    if (busy) return;
    loadExample(true).catch(error => note(error.message, true));
  };
  $('temporal-solve').onclick = () => solve().catch(error => note(error.message, true));
  $('temporal-download').onclick = () => {
    if (lastReport) download(`temporal-cert-${lastReport.plan.name}.json`, lastReport);
  };
  api('temporal-examples').then(data => {
    examples = data.examples;
    fillExamples();
    return loadExample(true);
  }).catch(error => note(`时段场景索引加载失败：${error.message}`, true));
}

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', init);
} else {
  init();
}
