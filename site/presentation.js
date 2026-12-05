import {el} from './client.js';

export function summary(graph, result) {
  el('graph-label').textContent = `${graph.name} · ${graph.source} → ${graph.sink} · ${graph.nodes.length} 节点 / ${graph.edges.length} 边`;
  el('value').textContent = result.value;
  el('cut-value').textContent = result.cut.capacity;
  el('cut-edges').textContent = result.cut.outgoing.length ? result.cut.outgoing.join('、') : '无跨割边';
  el('step-count').textContent = result.step_count;
  el('step').max = result.step_count;
  el('side').value = result.source_side.join(' ');
  el('goal').value = result.value + 1;
}

export function frame(graph, current, cut, selected, select) {
  el('step').value = current.index;
  el('step-label').textContent = `第 ${current.index} / ${current.total_steps} 步`;
  el('prev').disabled = current.index === 0;
  el('next').disabled = current.final;
  el('trace-value').textContent = `本步净流 ${current.value}${current.step ? `（+${current.step.units}）` : ''}`;
  const path = current.step ? current.step.path : [];
  el('path').replaceChildren(...path.map(arc => item('li', `${arc.tail} → ${arc.head} · ${arc.edge}${arc.direction < 0 ? ' · 反向撤流' : ''}`, arc.direction < 0 ? 'reverse' : '')));
  el('edges').replaceChildren(...graph.edges.map(edge => {
    const row = document.createElement('tr');
    row.dataset.active = String(edge.id === selected);
    const identity = document.createElement('td');
    const button = item('button', edge.id, 'edge-button');
    button.type = 'button';
    button.setAttribute('aria-pressed', String(edge.id === selected));
    button.onclick = () => select(edge.id);
    identity.append(button);
    const flow = item('td', `${current.flow[edge.id]} / ${edge.capacity}`);
    const bar = item('span', '', 'bar');
    const fill = item('span', '');
    fill.style.width = `${edge.capacity ? 100 * current.flow[edge.id] / edge.capacity : 0}%`;
    bar.setAttribute('aria-hidden', 'true');
    bar.append(fill);
    flow.append(bar);
    row.append(identity, item('td', `${edge.tail} → ${edge.head}`), flow,
      item('td', cut.outgoing.includes(edge.id) ? '跨割' : '—', 'cut-edge'));
    return row;
  }));
}

function item(tag, text, style = '') {
  const node = document.createElement(tag);
  node.textContent = text;
  node.className = style;
  return node;
}

const EXPLANATION_LABEL = {
  series_complementarity: '三串联互补（缺一不可）',
  substitution: '共享通道替代 / 争夺剩余容量',
  pair_amplification: '成对放大',
  combined_carrier: '多编辑联合承载',
  single_edge_carrier: '单编辑即承载全部变化',
  witness_carrier: '已找到复现组合（必要性待补核）',
  full_set_required: '只有全部编辑合用才有效',
  no_joint_change: '联合净变化为零',
  not_established: '预算内尚未确立归因',
};

const FINDING_LABEL = {
  series_complementarity: '串联瓶颈组',
  essential_group: '必需组合',
  interacting_group: '交互组合',
  pair_amplification: '成对放大',
  pair_substitution: '替代 / 抵消',
  pair_additive: '成对可加',
  zero_marginal: '零边际（冗余 / 替代）',
  positive_marginal: '正边际（互补推进）',
  negative_marginal: '负边际（抵消）',
};

function cutText(cut) {
  return `割容量 ${cut.capacity} · 源侧 {${cut.source_side.join(', ')}} · 跨出 [${cut.outgoing.join('、') || '无'}]`;
}

export function attributionText(attr) {
  const c = attr.conclusion;
  const lines = [];
  lines.push(`归因结论：${c.status === 'verified' ? '已证实' : '证据未决'} · ${EXPLANATION_LABEL[c.explanation] || c.explanation}`);
  lines.push(c.message);
  lines.push(`联合最大流 ${c.base_value} → ${c.full_value}（Δ ${c.joint_delta}）；承载子组合 [${c.carrier.join('、') || '∅'}]` +
    (c.carrier_id ? ` · 图地址 ${c.carrier_id.slice(0, 12)}` : ''));
  lines.push(`重算 ${attr.recomputes}/${attr.budget} 次 · 预算耗尽：${attr.budget_exhausted ? '是' : '否'} · 组合已测全：${attr.complete ? '是' : '否'} · 未测 ${attr.untested_count} 个（未测不记零）`);
  lines.push('');
  lines.push('已实测子组合证据（每条均可凭图地址经 solve/compare 复算）：');
  for (const record of attr.evidence) {
    const tag = record.kind === 'base' ? '原图' : record.kind === 'full' ? '全量' : `第 ${record.probe} 次`;
    const combo = record.combination.length ? record.combination.join('+') : '∅';
    lines.push(`  · [${tag}] ${combo}：最大流 ${record.value}（Δ ${record.delta >= 0 ? '+' : ''}${record.delta}）`);
    lines.push(`      ${cutText(record.cut)} · 地址 ${record.id.slice(0, 12)}`);
  }
  if (attr.findings.length) {
    lines.push('');
    lines.push('交互证据：');
    for (const f of attr.findings) {
      const name = FINDING_LABEL[f.type] || f.type;
      if (f.type === 'pair_substitution' || f.type === 'pair_amplification' || f.type === 'pair_additive') {
        lines.push(`  · ${name} [${f.edges.join(' + ')}]：单边 ${f.single.value} / ${f.single_other.value}，合用 ${f.pair.value}，交互量 ${f.interaction}`);
        for (const cut of f.candidate_cuts) lines.push(`      候选割：${cutText(cut)}`);
      } else if (f.type === 'series_complementarity' || f.type === 'essential_group' || f.type === 'interacting_group') {
        lines.push(`  · ${name} [${f.edges.join(' + ')}]：组合值 ${f.value}（Δ ${f.delta}）`);
        for (const removal of f.removals) {
          lines.push(`      移除 ${removal.edge} → [${removal.removal_combination.join('+')}] 值 ${removal.removal_value}，该边边际 ${removal.marginal}`);
        }
        for (const cut of f.candidate_cuts.slice(0, 2)) lines.push(`      候选割：${cutText(cut)}`);
      } else {
        lines.push(`  · ${name}：加入 ${f.added} 到 [${f.context.join('+') || '∅'}]，边际 ${f.marginal}（${f.context_value} → ${f.joint_value}）`);
      }
    }
  }
  if (attr.untested.length) {
    const shown = attr.untested.map(item => item.combination.join('+') || '∅').join('；');
    lines.push('');
    lines.push(`未测组合 ${attr.untested_count} 个${attr.untested_truncated ? `（仅列优先级最高的 ${attr.untested.length} 个）` : ''}，不得按零变化解释：${shown}`);
  }
  return lines.join('\n');
}
