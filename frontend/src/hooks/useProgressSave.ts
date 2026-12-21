import { useQueryClient } from "@tanstack/react-query";
import type { ScreeningItem } from "../lib/experience";
import { RefObject, useEffect } from "react";

import { apiClient } from "../lib/api";

const SAVE_INTERVAL_MS = 10000;

/**
 * Progress persistence: POST /movies/progress/ (movies AND episodes use the
 * same endpoint) every 10s and a final save on unmount/content switch.
 * Volume/speed ride along so the backend can restore them elsewhere.
 */
export function useProgressSave(
  videoRef: RefObject<HTMLVideoElement | null>,
  hash: string | undefined,
) {
  const client = useQueryClient();
  useEffect(() => {
    if (!hash) return;

    let last = "";
    const save = () => {
      const video = videoRef.current;
      if (!video || !video.currentTime) return;
      const signature = [
        video.currentTime,
        video.volume,
        video.playbackRate,
      ].join("|");
      if (last === signature) return;
      last = signature;
      const time = video.currentTime;
      const duration = video.duration;
      apiClient
        .saveProgress({
          hash,
          time,
          volume: video.volume,
          speed: video.playbackRate,
        })
        .then(() =>
          client.setQueryData<ScreeningItem>(
            ["screening", hash],
            (item) => item && { ...item, progress: { time, duration } },
          ),
        )
        .catch(() => {
          if (last === signature) last = "";
        });
    };

    const video = videoRef.current;
    video?.addEventListener("pause", save);
    window.addEventListener("pagehide", save);
    const interval = window.setInterval(save, SAVE_INTERVAL_MS);
    return () => {
      window.removeEventListener("pagehide", save);
      video?.removeEventListener("pause", save);
      window.clearInterval(interval);
      save();
    };
  }, [videoRef, hash, client]);
}
