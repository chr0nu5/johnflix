import { useCallback, useEffect, useRef, useState } from "react";

const HIDE_DELAY_MS = 3000;

/**
 * Auto-hide chrome: visible on interaction, hidden after 3s while playing.
 * Always visible while paused or while any menu is open ("pinned").
 */
export function useControlsVisibility(isPlaying: boolean) {
  const [visible, setVisible] = useState(true);
  const [pinCount, setPinCount] = useState(0);

  const timerRef = useRef<number | undefined>(undefined);
  const visibleRef = useRef(true);
  visibleRef.current = visible;
  const playingRef = useRef(isPlaying);
  playingRef.current = isPlaying;
  const pinRef = useRef(0);
  pinRef.current = pinCount;

  const clearTimer = useCallback(() => {
    if (timerRef.current) {
      window.clearTimeout(timerRef.current);
      timerRef.current = undefined;
    }
  }, []);

  const poke = useCallback(() => {
    setVisible(true);
    clearTimer();
    if (playingRef.current && pinRef.current === 0) {
      timerRef.current = window.setTimeout(() => setVisible(false), HIDE_DELAY_MS);
    }
  }, [clearTimer]);

  const hide = useCallback(() => {
    if (playingRef.current && pinRef.current === 0) {
      clearTimer();
      setVisible(false);
    }
  }, [clearTimer]);

  const toggle = useCallback(() => {
    if (visibleRef.current) hide();
    else poke();
  }, [hide, poke]);

  /** Menus keep the chrome pinned while open. */
  const pin = useCallback((open: boolean) => {
    setPinCount((count) => Math.max(0, count + (open ? 1 : -1)));
  }, []);

  useEffect(() => {
    if (!isPlaying || pinCount > 0) {
      clearTimer();
      setVisible(true);
    } else {
      poke();
    }
  }, [isPlaying, pinCount, clearTimer, poke]);

  useEffect(() => clearTimer, [clearTimer]);

  return { visible, poke, hide, toggle, pin };
}
