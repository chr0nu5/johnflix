/**
 * Tracks whether the user has interacted with the page this session.
 *
 * Browsers allow audible autoplay only after a user gesture; once any
 * click/keypress happens, previews may start WITH sound. We listen once,
 * capture-phase, and never remove the flag.
 */

let interacted = false;

function markInteracted() {
  interacted = true;
  window.removeEventListener("pointerdown", markInteracted, true);
  window.removeEventListener("keydown", markInteracted, true);
}

if (typeof window !== "undefined") {
  window.addEventListener("pointerdown", markInteracted, true);
  window.addEventListener("keydown", markInteracted, true);
}

export function hasUserInteracted(): boolean {
  return interacted;
}

const PREVIEW_MUTE_KEY = "nova_preview_muted";

export function previewMuted(): boolean {
  try {
    return localStorage.getItem(PREVIEW_MUTE_KEY) !== "false";
  } catch {
    return true;
  }
}

export function setPreviewMuted(muted: boolean): void {
  try {
    localStorage.setItem(PREVIEW_MUTE_KEY, muted ? "true" : "false");
  } catch {
    /* non-fatal */
  }
}
