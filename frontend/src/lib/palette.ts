/**
 * Dominant-color extraction from artwork.
 *
 * The UI breathes with the content: spotlight halos, billboard tints and
 * hover glows use the artwork's own palette instead of a fixed accent.
 * Images are sampled tiny (24x24) via canvas; results are memoised. B2
 * serves CORS headers, but any failure (tainted canvas, network) falls
 * back to the aurora primary so the UI never breaks.
 */

export interface RGB {
  r: number;
  g: number;
  b: number;
}

const FALLBACK: RGB = { r: 255, g: 105, b: 61 }; // Lume
const SAMPLE = 24;

const cache = new Map<string, Promise<RGB>>();

function saturation({ r, g, b }: RGB): number {
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  return max === 0 ? 0 : (max - min) / max;
}

function extract(img: HTMLImageElement): RGB {
  const canvas = document.createElement("canvas");
  canvas.width = SAMPLE;
  canvas.height = SAMPLE;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return FALLBACK;
  ctx.drawImage(img, 0, 0, SAMPLE, SAMPLE);
  const { data } = ctx.getImageData(0, 0, SAMPLE, SAMPLE);

  /* Coarse 4-bit-per-channel buckets; score = count * (saturation + 0.15)
   * so lively colors win over big gray/black areas. */
  const buckets = new Map<number, { rgb: RGB; count: number }>();
  for (let i = 0; i < data.length; i += 4) {
    const r = data[i];
    const g = data[i + 1];
    const b = data[i + 2];
    const luma = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    if (luma < 18 || luma > 242) continue; // skip near-black/white
    const key = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
    const bucket = buckets.get(key);
    if (bucket) {
      bucket.count += 1;
    } else {
      buckets.set(key, { rgb: { r, g, b }, count: 1 });
    }
  }

  let best: RGB = FALLBACK;
  let bestScore = 0;
  for (const { rgb, count } of buckets.values()) {
    const score = count * (saturation(rgb) + 0.15);
    if (score > bestScore) {
      bestScore = score;
      best = rgb;
    }
  }
  return best;
}

export function dominantColor(url: string | null | undefined): Promise<RGB> {
  if (!url) return Promise.resolve(FALLBACK);
  const cached = cache.get(url);
  if (cached) return cached;

  const promise = new Promise<RGB>((resolve) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.decoding = "async";
    img.onload = () => {
      try {
        resolve(extract(img));
      } catch {
        resolve(FALLBACK);
      }
    };
    img.onerror = () => resolve(FALLBACK);
    img.src = url;
  });
  cache.set(url, promise);
  return promise;
}

export const rgbCss = ({ r, g, b }: RGB, alpha = 1): string =>
  `rgb(${r} ${g} ${b} / ${alpha})`;

/** Lift very dark palettes so glows stay visible on the deep-space bg. */
export function brighten(color: RGB, min = 90): RGB {
  const max = Math.max(color.r, color.g, color.b);
  if (max >= min) return color;
  const k = min / Math.max(max, 1);
  return {
    r: Math.min(255, Math.round(color.r * k)),
    g: Math.min(255, Math.round(color.g * k)),
    b: Math.min(255, Math.round(color.b * k)),
  };
}
