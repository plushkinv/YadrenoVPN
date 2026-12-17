/** One store for direct rendering, the frame transport and synthetic fixtures. */
export class RuntimeStore {
  state;
  call;
  native;
  listeners = new Set();
  constructor(state, call, native) {
    this.state = state;
    this.call = call;
    this.native = native;
  }
  getSnapshot = () => this.state;
  subscribe = (listener) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };
  update(state) {
    this.state = state;
    this.listeners.forEach((listener) => listener());
  }
}
