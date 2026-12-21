import { isHiddenMode } from "../lib/hidden";
import { useSiteConfig } from "../lib/config";
import { RefObject, useEffect, useRef } from "react";

import { apiClient } from "../lib/api";
import type { PlayerContent } from "./useMediaContent";

const HEARTBEAT_INTERVAL_MS = 15000;

export interface HeartbeatContextData {
  has_next_episode: boolean;
  has_next_movie: boolean;
  show_recommendations: boolean;
}

/**
 * Astra player heartbeat: immediate beat + every 15s, so the agent knows
 * what's on screen. Errors are always swallowed — the agent being down must
 * never affect playback.
 */
export function useAstraHeartbeat({
  videoRef,
  content,
  extrasRef,
}: {
  videoRef: RefObject<HTMLVideoElement | null>;
  content: PlayerContent | null;
  extrasRef: RefObject<HeartbeatContextData>;
}) {
  const enabled = useSiteConfig().config.agent.enabled;
  const sessionIdRef = useRef(
    `player-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`,
  );

  useEffect(() => {
    if (!content || !enabled || isHiddenMode()) return;

    const beat = () => {
      if (isHiddenMode()) return;
      const video = videoRef.current;
      if (!video) return;
      const current = video.currentTime || 0;
      const total = video.duration || content.data.duration || 0;
      apiClient
        .post("/agent/player-context/heartbeat/", {
          session_id: sessionIdRef.current,
          current_page: window.location.pathname,
          current_media_hash: content.data.hash,
          media_type: content.type,
          is_playing: !video.paused,
          current_time: current,
          duration: total,
          progress_pct: total > 0 ? (current / total) * 100 : 0,
          playback_rate: video.playbackRate,
          volume: video.volume,
          context_data: { ...extrasRef.current },
        })
        .catch(() => {
          /* ignore heartbeat errors */
        });
    };

    beat();
    const interval = window.setInterval(beat, HEARTBEAT_INTERVAL_MS);
    return () => window.clearInterval(interval);
  }, [enabled, videoRef, content, extrasRef]);
}
