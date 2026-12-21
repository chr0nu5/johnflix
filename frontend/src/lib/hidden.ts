import { useEffect } from "react";

/** True when the current user is a superuser with hidden mode active. */
export function isHiddenMode(): boolean {
  try {
    return (
      localStorage.getItem("is_superuser") === "true" &&
      localStorage.getItem("hidden") === "true"
    );
  } catch {
    return false;
  }
}

export function isSuperuser(): boolean {
  try {
    return localStorage.getItem("is_superuser") === "true";
  } catch {
    return false;
  }
}

/** Reflect hidden mode on <html data-mode="restricted"> (wine accent). */
export function applyModeAttribute(): void {
  const root = document.documentElement;
  if (isHiddenMode()) {
    root.setAttribute("data-mode", "restricted");
  } else {
    root.removeAttribute("data-mode");
  }
}

function isEditableTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    target.tagName === "INPUT" ||
    target.tagName === "TEXTAREA" ||
    target.isContentEditable
  );
}

/**
 * Global keyboard listener: typing "hidden" + Enter enables hidden mode,
 * "normal" + Enter disables it. Superuser only, ignored inside inputs.
 * Performs a full reload to "/" exactly like the legacy app.
 */
export function useHiddenModeListener(): void {
  useEffect(() => {
    let buffer = "";

    const onKeyDown = (event: KeyboardEvent) => {
      if (isEditableTarget(event.target)) {
        return;
      }
      if (!isSuperuser()) {
        return;
      }

      if (event.key === "Enter") {
        if (buffer === "hidden") {
          localStorage.setItem("hidden", "true");
          window.location.href = "/";
        } else if (buffer === "normal") {
          localStorage.setItem("hidden", "false");
          window.location.href = "/";
        }
        buffer = "";
        return;
      }

      if (event.key === "Backspace") {
        buffer = buffer.slice(0, -1);
        return;
      }

      if (/^[a-z]$/i.test(event.key)) {
        buffer = (buffer + event.key.toLowerCase()).slice(-6);
      }
    };

    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);
}
