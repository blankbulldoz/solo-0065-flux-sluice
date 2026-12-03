export const el = id => document.getElementById(id);

export async function api(route, payload) {
  const options = payload === undefined ? {} : {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(payload),
  };
  const result = await fetch(`/sluice/v1/${route}`, options);
  const body = await result.json();
  if (!result.ok) throw new Error(body.error || '操作失败');
  return body;
}

export function parsed(id) {
  try { return JSON.parse(el(id).value); }
  catch { throw new Error('请输入有效的 JSON'); }
}

export function notice(text, error = false) {
  el('notice').dataset.error = String(error);
  el('notice').textContent = text;
}

export function option(value, label) {
  const item = document.createElement('option');
  item.value = value;
  item.textContent = label;
  return item;
}

export function download(name, value) {
  const ref = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], {type: 'application/json'}));
  const link = document.createElement('a');
  link.href = ref;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(ref), 1000);
}
