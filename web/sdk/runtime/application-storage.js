let storage;
export function bindApplicationStorage(value) {
  storage = value;
}
export function stored(key, fallback) {
  return storage.get(key, fallback);
}
export function remember(key, value) {
  storage.set(key, value);
}
