import { create } from "zustand";

/* Player settings persisted with the exact legacy localStorage keys. */
const VOLUME_KEY = "player_volume";
const RATE_KEY = "player_playbackRate";
const FIT_KEY = "player_objectFit";

export type PlayerObjectFit = "contain" | "cover";

function readNumber(key: string, fallback: number): number {
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) {
      return fallback;
    }
    const value = parseFloat(raw);
    return Number.isFinite(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

function readFit(): PlayerObjectFit {
  try {
    return localStorage.getItem(FIT_KEY) === "cover" ? "cover" : "contain";
  } catch {
    return "contain";
  }
}

interface PlayerSettingsState {
  volume: number;
  playbackRate: number;
  objectFit: PlayerObjectFit;
  setVolume: (volume: number) => void;
  setPlaybackRate: (rate: number) => void;
  setObjectFit: (fit: PlayerObjectFit) => void;
}

export const usePlayerSettings = create<PlayerSettingsState>()((set) => ({
  volume: readNumber(VOLUME_KEY, 1),
  playbackRate: readNumber(RATE_KEY, 1),
  objectFit: readFit(),
  setVolume: (volume) => {
    try {
      localStorage.setItem(VOLUME_KEY, String(volume));
    } catch {
      /* ignore storage errors */
    }
    set({ volume });
  },
  setPlaybackRate: (playbackRate) => {
    try {
      localStorage.setItem(RATE_KEY, String(playbackRate));
    } catch {
      /* ignore storage errors */
    }
    set({ playbackRate });
  },
  setObjectFit: (objectFit) => {
    try {
      localStorage.setItem(FIT_KEY, objectFit);
    } catch {
      /* ignore storage errors */
    }
    set({ objectFit });
  },
}));
