import "@testing-library/jest-dom/vitest";

// jsdom has no matchMedia: motion is allowed by default; a test that needs reduced motion stubs it.
if (!window.matchMedia) {
  window.matchMedia = (query: string) =>
    ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
      onchange: null,
    }) as MediaQueryList;
}

// jsdom has no IntersectionObserver: nothing scrolls into view in tests.
if (!("IntersectionObserver" in window)) {
  class NoObserver {
    observe() {}
    unobserve() {}
    disconnect() {}
    takeRecords() {
      return [];
    }
  }
  // Assigned, not stubbed: `vi.unstubAllGlobals()` in a test must not take it away.
  (window as unknown as { IntersectionObserver: unknown }).IntersectionObserver = NoObserver;
}

// jsdom has no modal <dialog>: showModal and close only toggle `open`.
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function showModal() {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close() {
    this.removeAttribute("open");
  };
}
