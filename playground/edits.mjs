// The one-click edits of starts.json: text to swap in the source, and settings
// that go with it. An edit can be taken back the same way.

export const isOn = (edit, state) => edit.swap.every(([, now]) => state.source.includes(now))
  && Object.entries(edit.set).every(([k, v]) => k === 'inputs' ? JSON.stringify(state.inputs) === JSON.stringify(v)
    : typeof v === 'object' ? Object.entries(v).every(([n, x]) => state[k][n] === x) : state[k] === v);

// The state with the edit made or taken back, or null when the lines it needs
// are no longer there.
export function toggle(edit, state) {
  const on = isOn(edit, state), changes = on ? edit.unset : edit.set;
  let {source} = state;
  for (const [was, now] of edit.swap) {
    const [from, to] = on ? [now, was] : [was, now];
    if (source.split(from).length !== 2) return null;
    source = source.replace(from, () => to);
  }
  const next = {...state, source};
  for (const [k, v] of Object.entries(changes)) next[k] = Array.isArray(v) || typeof v !== 'object' ? v : {...state[k], ...v};
  return next;
}
