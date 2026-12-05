import {el} from './client.js';

const ORIGIN = {prefix: '原始前缀', manual: '手动试走', auto: '自动续解'};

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
  el('step').max = current.total_steps;
  const origin = current.step && current.step.origin ? ` · ${ORIGIN[current.step.origin]}` : '';
  el('step-label').textContent = `第 ${current.index} / ${current.total_steps} 步${origin}`;
  el('prev').disabled = current.index === 0;
  el('next').disabled = current.final;
  el('trace-value').textContent = `本步净流 ${current.value}${current.step ? `（+${current.step.units}）` : ''}`;
  const path = current.step ? current.step.path : [];
  const manual = current.step && current.step.origin === 'manual';
  el('path').replaceChildren(...path.map(arc => item('li', `${arc.tail} → ${arc.head} · ${arc.edge}${arc.direction < 0 ? ' · 反向撤流' : ''}`,
    [arc.direction < 0 ? 'reverse' : '', manual ? 'manual' : ''].filter(Boolean).join(' '))));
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
