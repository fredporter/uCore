// Node 26 defines a global `localStorage` that stays undefined unless the process
// is started with --localstorage-file. That global shadows the one jsdom installs,
// so storage-backed stores crash on init and every storage test fails. Give the
// suite a working in-memory store instead of depending on the runner's Node build.
const memory = new Map<string, string>();

const memoryStorage: Storage = {
  get length() {
    return memory.size;
  },
  clear: () => {
    memory.clear();
  },
  getItem: (key: string) => (memory.has(key) ? memory.get(key)! : null),
  key: (index: number) => Array.from(memory.keys())[index] ?? null,
  removeItem: (key: string) => {
    memory.delete(key);
  },
  setItem: (key: string, value: string) => {
    memory.set(key, String(value));
  },
};

function install(name: "localStorage" | "sessionStorage"): void {
  const existing = (globalThis as Record<string, unknown>)[name];
  if (existing) return;
  Object.defineProperty(globalThis, name, {
    value: memoryStorage,
    configurable: true,
    writable: true,
  });
}

install("localStorage");
install("sessionStorage");

export {};
