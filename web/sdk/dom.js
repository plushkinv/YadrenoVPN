// Native DOM helpers for the stock views. A page may also return a regular DOM node.
let current;
let sequence = 0;
const pending = new Set();
const svg = 'http://www.w3.org/2000/svg';

function flush() {
  const jobs = [...pending];
  pending.clear();
  for (const draw of jobs) draw();
}
export function drawNow(action) {
  action();
  flush();
}

function slot() {
  const { values, invalidate } = current;
  return values[current.index++] ??= { invalidate };
}
function changed(entry, dependencies) {
  const old = entry.dependencies;
  entry.dependencies = dependencies;
  return !old || !dependencies || old.length !== dependencies.length ||
    dependencies.some((value, i) => !Object.is(value, old[i]));
}

export function localState(initial) {
  const entry = slot();
  if (!entry.set) {
    entry.value = typeof initial === 'function' ? initial() : initial;
    entry.set = next => {
      const value = typeof next === 'function' ? next(entry.value) : next;
      if (Object.is(value, entry.value)) return;
      entry.value = value;
      entry.invalidate();
    };
  }
  return [entry.value, entry.set];
}
export function memoize(read, dependencies) {
  const entry = slot();
  if (changed(entry, dependencies)) entry.value = read();
  return entry.value;
}
export const stableCallback = (fn, dependencies) => memoize(() => fn, dependencies);
export const elementRef = initial => memoize(() => ({ current: initial }), []);
export const elementId = () => memoize(() => 'field-' + ++sequence, []);

export function afterUpdate(setup, dependencies) {
  const entry = slot();
  if (changed(entry, dependencies)) current.effects.push(() => {
    entry.stop?.();
    const cleanup = setup();
    entry.stop = typeof cleanup === 'function' ? cleanup : undefined;
  });
}
export const afterPaint = afterUpdate;
export function watchStore(subscribe, read) {
  const invalidate = current.invalidate;
  const snapshot = read();
  afterUpdate(() => {
    const stop = subscribe(invalidate);
    if (!Object.is(snapshot, read())) invalidate();
    return stop;
  }, [subscribe, read]);
  return snapshot;
}

export function createScope(initial) {
  const scope = {
    initial,
    Provider({ value, children }) {
      current.context = new Map(current.context).set(scope, value);
      return children;
    },
  };
  return scope;
}
export const contextValue = scope => current.context.get(scope) ?? scope.initial;
export const Group = ({ children }) => children;
export function el(tag, attrs, ...items) {
  const props = { ...attrs };
  if (items.length) props.children = items.length === 1 ? items[0] : items;
  return { tag, props };
}
export const withAttributes = (element, attrs) => el(element.tag, { ...element.props, ...attrs });

function attributes(node, before, props) {
  for (const key of new Set([...Object.keys(before), ...Object.keys(props)])) {
    const value = props[key];
    if (key === 'children' || key === 'key' || key === 'value' || key === 'checked') continue;
    if (Object.is(value, before[key])) continue;
    if (key === 'ref') {
      if (before.ref?.current === node) before.ref.current = null;
      if (value) value.current = node;
    } else if (key === 'trustedHtml') {
      node.innerHTML = value ?? '';
    } else if (/^on[A-Z]/.test(key)) {
      const event = key.slice(2).toLowerCase();
      if (before[key]) node.removeEventListener(event, before[key]);
      if (value) node.addEventListener(event, value);
    } else if (key === 'style') {
      node.removeAttribute('style');
      Object.assign(node.style, value);
    } else {
      const attr = key === 'className' ? 'class' : key === 'htmlFor' ? 'for' : key;
      const flag = typeof value === 'boolean' && !/^(aria-|data-)/.test(attr);
      if (value == null || flag && !value) node.removeAttribute(attr);
      else node.setAttribute(attr, flag ? '' : String(value));
    }
  }
}

function dispose(entry, cursor) {
  for (const item of entry.values) item.stop?.();
  for (const child of entry.slots.values()) cursor = dispose(child, cursor);
  if (entry.props?.ref?.current === entry.node && entry.node) entry.props.ref.current = null;
  if (cursor && cursor === entry.node) cursor = cursor.nextSibling;
  entry.node?.remove();
  return cursor;
}

// Reuse the actual controls, dialogs and frames in place. Do not redraw a child
// application mounted independently in a container without declarative children.
function paint(parent, items, owner, cursor = parent.firstChild) {
  const previous = owner.slots;
  const slots = owner.slots = new Map();
  const children = [items].flat(Infinity);
  const keys = new Set();
  for (const [i, item] of children.entries()) {
    if (item != null && typeof item !== 'boolean') keys.add(item.props?.key == null ? i : ':' + item.props.key);
  }
  // Remove obsolete siblings before positioning retained nodes. Moving a form
  // or iframe, even inside its parent, loses focus or reloads the document.
  for (const [key, entry] of previous) {
    if (!keys.has(key)) {
      cursor = dispose(entry, cursor);
      previous.delete(key);
    }
  }
  for (const [i, item] of children.entries()) {
    if (item == null || typeof item === 'boolean') continue;
    const tag = item instanceof Node ? item : item.tag ?? '#text';
    const props = item.props ?? {};
    const key = props.key == null ? i : ':' + props.key;
    let entry = previous.get(key);
    if (entry && entry.tag !== tag) {
      cursor = dispose(entry, cursor);
      entry = null;
    }
    previous.delete(key);
    entry ??= { tag, values: [], slots: new Map() };
    slots.set(key, entry);
    if (typeof tag === 'function') {
      const saved = current;
      current = Object.assign(entry, { index: 0, invalidate: owner.invalidate, effects: owner.effects, context: owner.context });
      try {
        cursor = paint(parent, tag(props), entry, cursor);
      } finally {
        current = saved;
      }
      continue;
    }
    const node = entry.node ??= tag instanceof Node ? tag :
      tag === '#text' ? document.createTextNode('') :
      tag === 'svg' || parent.namespaceURI === svg ? document.createElementNS(svg, tag) : document.createElement(tag);
    if (cursor && cursor.parentNode !== parent) cursor = null;
    if (node !== cursor) parent.insertBefore(node, cursor);
    cursor = node.nextSibling;
    if (tag === '#text') {
      if (node.data !== String(item)) node.data = String(item);
    } else if (!(tag instanceof Node)) {
      attributes(node, entry.props ?? {}, props);
      if ('children' in props || entry.slots.size) {
        entry.context = owner.context;
        entry.effects = owner.effects;
        entry.invalidate = owner.invalidate;
        paint(node, props.children, entry);
      }
      if (props.value != null && node.value !== String(props.value)) node.value = String(props.value);
      if (props.checked != null && node.checked !== props.checked) node.checked = props.checked;
      entry.props = props;
    }
  }
  for (const entry of previous.values()) {
    while (cursor && cursor.parentNode === parent && cursor === entry.node) cursor = cursor.nextSibling;
    dispose(entry);
  }
  return cursor;
}

export function mountView(element, view, onError) {
  let active = true;
  const owner = { context: new Map(), slots: new Map(), values: [], invalidate() {
    if (!active || pending.has(draw)) return;
    if (!pending.size) queueMicrotask(flush);
    pending.add(draw);
  } };
  function close() {
    active = false;
    pending.delete(draw);
    dispose(owner);
    element.replaceChildren();
  }
  function draw() {
    if (!active) return;
    try {
      owner.effects = [];
      paint(element, el(view), owner);
      for (const apply of owner.effects) apply();
    } catch (error) {
      close();
      console.error(error);
      onError(error);
    }
  }
  draw();
  return close;
}
