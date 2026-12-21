import type { HomeMovie } from "./types";

/** Accepts either a bare array or a DRF-style {results: []} payload. */
export function normalizeList<T>(payload: unknown): T[] {
  if (Array.isArray(payload)) {
    return payload as T[];
  }
  if (
    payload &&
    typeof payload === "object" &&
    Array.isArray((payload as { results?: unknown }).results)
  ) {
    return (payload as { results: T[] }).results;
  }
  return [];
}

/** Where a media card should navigate when clicked. */
export function playTarget(item: HomeMovie): string {
  if (item.preview_episode?.hash) {
    return `/player/${item.preview_episode.hash}`;
  }
  if (item.first_episode_hash) {
    return `/player/${item.first_episode_hash}`;
  }
  if (item.type === "media") {
    return `/media/${item.hash}`;
  }
  if (item.type === "content") {
    return `/content/${item.hash}`;
  }
  return `/player/${item.hash}`;
}

export function progressPercent(item: HomeMovie): number {
  if (!item.progress || !item.progress.duration) {
    return 0;
  }
  return Math.min((item.progress.time / item.progress.duration) * 100, 100);
}

export function yearOf(date?: string | null): string | null {
  if (!date) {
    return null;
  }
  const year = new Date(date).getFullYear();
  return Number.isFinite(year) ? String(year) : null;
}

/** Extract ?page= from a DRF `next` URL. */
export function pageFromUrl(url: string | null): number | undefined {
  if (!url) {
    return undefined;
  }
  try {
    const page = new URL(url, window.location.origin).searchParams.get("page");
    return page ? Number(page) : undefined;
  } catch {
    return undefined;
  }
}
