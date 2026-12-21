import { useEffect, useRef } from "react";

export type ShortcutHandlers = Partial<
  Record<string, (event: KeyboardEvent) => void>
>;

/**
 * Global player keyboard shortcuts, keyed by KeyboardEvent.code.
 * Suppressed while the Astra chat is open (`astra-no-scroll` on html/body)
 * or while typing in an editable element. When the exit modal is open only
 * Enter (confirm) and Escape (cancel) are handled.
 */
export function usePlayerShortcuts({
  exitOpen,
  onExitConfirm,
  onExitCancel,
  handlers,
}: {
  exitOpen: boolean;
  onExitConfirm: () => void;
  onExitCancel: () => void;
  handlers: ShortcutHandlers;
}) {
  const stateRef = useRef({ exitOpen, onExitConfirm, onExitCancel, handlers });
  stateRef.current = { exitOpen, onExitConfirm, onExitCancel, handlers };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        document.body.classList.contains("astra-no-scroll") ||
        document.documentElement.classList.contains("astra-no-scroll")
      ) {
        return;
      }

      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }

      const state = stateRef.current;
      if (state.exitOpen) {
        if (event.code === "Enter") {
          event.preventDefault();
          state.onExitConfirm();
        } else if (event.code === "Escape") {
          event.preventDefault();
          state.onExitCancel();
        }
        return;
      }

      const handler = state.handlers[event.code];
      if (handler) {
        event.preventDefault();
        handler(event);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
