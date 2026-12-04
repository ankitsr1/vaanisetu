import '@testing-library/jest-dom/vitest';

if (!window.matchMedia) {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: (query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addListener: () => {},
      removeListener: () => {},
      addEventListener: () => {},
      removeEventListener: () => {},
      dispatchEvent: () => false,
    }),
  });
}

window.scrollTo = () => {};

// Provide clean Canvas 2D mock for JSDOM unit tests
HTMLCanvasElement.prototype.getContext = (() => ({
  clearRect: () => {},
  createLinearGradient: () => ({ addColorStop: () => {} }),
  beginPath: () => {},
  moveTo: () => {},
  lineTo: () => {},
  stroke: () => {},
  setTransform: () => {},
})) as unknown as typeof HTMLCanvasElement.prototype.getContext;
