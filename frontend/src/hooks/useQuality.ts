import { useEffect, type RefObject } from "react";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";

// Wall time, not media time. Seeking and playback speed cannot inflate the result.
export function useQuality(
  ref: RefObject<HTMLVideoElement | null>,
  hash: string | undefined,
  surface: string,
) {
  useEffect(() => {
    const video = ref.current;
    if (!hash || !video) return;
    const start = performance.now();
    let first: number | undefined,
      mode = "idle",
      last = start,
      played = 0,
      wait = 0,
      failed = false,
      done = false;
    function transition(to: string) {
      const t = performance.now();
      if (mode === "playing") played += t - last;
      if (mode === "waiting") wait += t - last;
      last = t;
      mode = to;
      if (to === "playing") first ??= t - start;
    }
    const play = () => transition("playing"),
      pause = () => transition("idle");
    const waiting = () => {
      if (first !== undefined && !video!.paused && !video!.seeking)
        transition("waiting");
    };
    const fail = () => {
      failed = true;
      pause();
    };
    function send() {
      pause();
      if (done || (!failed && first === undefined)) return;
      done = true;
      void apiClient
        .post("/cinema/quality/", {
          hash,
          hidden: isHiddenMode(),
          client: "web",
          surface,
          failed,
          startup_ms: first === undefined ? null : Math.round(first),
          played_ms: Math.round(played),
          stalled_ms: Math.round(wait),
        })
        .catch(() => {});
    }
    const handlers = {
      playing: play,
      waiting,
      pause,
      seeking: pause,
      error: fail,
      ended: send,
    };
    Object.entries(handlers).forEach(([e, fn]) =>
      video.addEventListener(e, fn),
    );
    window.addEventListener("pagehide", send);
    return () => {
      Object.entries(handlers).forEach(([e, fn]) =>
        video.removeEventListener(e, fn),
      );
      window.removeEventListener("pagehide", send);
      send();
    };
  }, [ref, hash, surface]);
}
