/** Small pure helpers shared by the player surfaces. */

/** Legacy speed ladder — ArrowUp/Down step through this exact list. */
export const PLAYBACK_SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2];

export function clamp(value: number, min: number, max: number): number {
  return Math.min(Math.max(value, min), max);
}

/** h:mm:ss above one hour, m:ss below — exact legacy format. */
export function formatTime(seconds: number): string {
  const safe = Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
  const h = Math.floor(safe / 3600);
  const m = Math.floor((safe % 3600) / 60);
  const s = Math.floor(safe % 60);
  if (h > 0) {
    return `${h}:${m.toString().padStart(2, "0")}:${s
      .toString()
      .padStart(2, "0")}`;
  }
  return `${m}:${s.toString().padStart(2, "0")}`;
}

/**
 * Genre/tag avatars may arrive as bucket-relative paths; everything else is
 * absolute. Join relative paths with the runtime cdn_base from /config/ —
 * never a hardcoded bucket URL.
 */
export function assetUrl(
  cdnBase: string,
  path?: string | null,
): string | undefined {
  if (!path) return undefined;
  return /^https?:\/\//i.test(path) ? path : `${cdnBase}${path}`;
}

export function yearOf(date?: string | null): string | null {
  if (!date) return null;
  const year = new Date(date).getFullYear();
  return Number.isFinite(year) ? String(year) : null;
}

export function formatMillions(value?: number | null): string | null {
  if (!value || value <= 0) return null;
  return `$${(value / 1_000_000).toFixed(0)}M`;
}
