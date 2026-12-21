import {
  createContext,
  ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
} from "react";

/**
 * In-app picture-in-picture (not the browser's native PiP).
 *
 * The state lives above the router so the floating window survives route
 * changes, and is mirrored to localStorage under the legacy key so it also
 * survives a reload.
 */

const STORAGE_KEY = "johnflix_pip_state";

export interface PiPMovie {
  hash: string;
  title: string;
  cover?: string | null;
  backdrop?: string | null;
  media: string;
  currentTime: number;
  duration: number;
  isPlaying: boolean;
  volume: number;
  playbackRate: number;
}

interface PiPContextValue {
  pipMovie: PiPMovie | null;
  activate: (movie: PiPMovie) => void;
  deactivate: () => void;
  update: (patch: Partial<PiPMovie>) => void;
  isActiveFor: (hash: string) => boolean;
}

const PiPContext = createContext<PiPContextValue>({
  pipMovie: null,
  activate: () => {},
  deactivate: () => {},
  update: () => {},
  isActiveFor: () => false,
});

function readStored(): PiPMovie | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as PiPMovie;
    return parsed && parsed.hash && parsed.media ? parsed : null;
  } catch {
    return null;
  }
}

export function PiPProvider({ children }: { children: ReactNode }) {
  const [pipMovie, setPipMovie] = useState<PiPMovie | null>(readStored);

  useEffect(() => {
    try {
      if (pipMovie) {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(pipMovie));
      } else {
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch {
      /* quota — non-fatal */
    }
  }, [pipMovie]);

  const activate = useCallback((movie: PiPMovie) => setPipMovie(movie), []);
  const deactivate = useCallback(() => setPipMovie(null), []);
  const update = useCallback((patch: Partial<PiPMovie>) => {
    setPipMovie((prev) => (prev ? { ...prev, ...patch } : prev));
  }, []);
  const isActiveFor = useCallback(
    (hash: string) => !!pipMovie && pipMovie.hash === hash,
    [pipMovie],
  );

  const value = useMemo(
    () => ({ pipMovie, activate, deactivate, update, isActiveFor }),
    [pipMovie, activate, deactivate, update, isActiveFor],
  );

  return <PiPContext.Provider value={value}>{children}</PiPContext.Provider>;
}

export function usePiP() {
  return useContext(PiPContext);
}
