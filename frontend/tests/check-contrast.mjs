import assert from "node:assert/strict";

// Check selected text on solid backgrounds. Canvas converts CSS colors to sRGB.
export async function checkContrast(page, selectors) {
  const samples = await page.evaluate(targets => {
    const ctx = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    function luminance(color) {
      ctx.fillStyle = color;
      ctx.fillRect(0, 0, 1, 1);
      const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data, value => {
        const c = value / 255;
        return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
      });
      return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }
    return targets.map(selector => {
      const node = document.querySelector(selector);
      if (!node?.getClientRects().length) throw new Error("Missing contrast target " + selector);
      let surface = node;
      while (getComputedStyle(surface).backgroundColor === "rgba(0, 0, 0, 0)") surface = surface.parentElement;
      const fg = luminance(getComputedStyle(node).color);
      const bg = luminance(getComputedStyle(surface).backgroundColor);
      return [selector, (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05)];
    });
  }, selectors);
  for (const [selector, ratio] of samples) assert(ratio >= 4.5, selector + " contrast " + ratio);
}
