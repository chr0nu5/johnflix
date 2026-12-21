import { useCallback, useEffect, useRef, useState } from "react";

import { apiClient } from "../lib/api";
import type { SubtitleInfo } from "../lib/types";

export interface SubtitleCue {
  startTime: number;
  endTime: number;
  text: string;
}

const TIME_LINE =
  /(\d{2}):(\d{2}):(\d{2})[.,](\d{3}) --> (\d{2}):(\d{2}):(\d{2})[.,](\d{3})/;

/** VTT/SRT parser — exact legacy regex `hh:mm:ss[.,]mmm --> …` per block. */
export function parseSubtitleText(subtitleText: string): SubtitleCue[] {
  return subtitleText
    .trim()
    .split(/\n\n+/)
    .map((block) => {
      const lines = block.split("\n");
      const timeLine = lines.find((line) => TIME_LINE.test(line));
      if (!timeLine) return null;
      const match = timeLine.match(TIME_LINE);
      if (!match) return null;

      const startTime =
        parseInt(match[1]) * 3600 +
        parseInt(match[2]) * 60 +
        parseInt(match[3]) +
        parseInt(match[4]) / 1000;
      const endTime =
        parseInt(match[5]) * 3600 +
        parseInt(match[6]) * 60 +
        parseInt(match[7]) +
        parseInt(match[8]) / 1000;

      const text = lines
        .slice(lines.indexOf(timeLine) + 1)
        .join("\n")
        .replace(/[^a-zA-Z0-9À-ÿ.,!?;:'"(){}\]\s\n-]/g, "")
        .trim();

      return { startTime, endTime, text };
    })
    .filter((cue): cue is SubtitleCue => cue !== null);
}

/** Active cue text at a given (already offset-adjusted) time. */
export function findCue(cues: SubtitleCue[], time: number): string {
  const cue = cues.find(
    (sub) => time >= sub.startTime && time <= sub.endTime,
  );
  return cue ? cue.text : "";
}

/**
 * Standard subtitle track: download + parse the sidecar file, offset state
 * (persisted server-side via POST /subtitles/adjust-offset/ — admin tuner)
 * and the enabled toggle. Resets whenever the content changes.
 */
export function useSubtitles(
  subtitle: SubtitleInfo | null | undefined,
  contentKey: string | undefined,
) {
  const [cues, setCues] = useState<SubtitleCue[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [offset, setOffset] = useState(0);
  const [tunerOpen, setTunerOpen] = useState(false);

  const subtitleRef = useRef(subtitle);
  subtitleRef.current = subtitle;
  const offsetRef = useRef(0);
  offsetRef.current = offset;

  useEffect(() => {
    setEnabled(false);
    setTunerOpen(false);
    setCues([]);
    const current = subtitleRef.current;
    setOffset(current?.time_offset || 0);

    if (!current?.url) return;
    let cancelled = false;
    const url = current.url;
    (async () => {
      try {
        const response = await fetch(url);
        const text = await response.text();
        if (!cancelled) setCues(parseSubtitleText(text));
      } catch (error) {
        console.error("Error downloading subtitle:", error);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [contentKey, subtitle?.url]);

  /** Optimistic local update + server persist (admin tuner). */
  const persistOffset = useCallback(async (newOffset: number) => {
    setOffset(newOffset);
    const current = subtitleRef.current;
    if (!current?.id) return;
    try {
      await apiClient.post("/subtitles/adjust-offset/", {
        subtitle_id: current.id,
        time_offset: newOffset,
      });
    } catch (error) {
      console.error("Error adjusting subtitle offset:", error);
    }
  }, []);

  const adjustOffset = useCallback(
    (delta: number) => {
      void persistOffset(Number((offsetRef.current + delta).toFixed(2)));
    },
    [persistOffset],
  );

  const resetOffset = useCallback(() => {
    void persistOffset(0);
  }, [persistOffset]);

  const toggle = useCallback(() => setEnabled((value) => !value), []);
  const enable = useCallback(() => setEnabled(true), []);
  const disable = useCallback(() => setEnabled(false), []);

  return {
    cues,
    enabled,
    offset,
    tunerOpen,
    hasSubtitle: !!subtitle?.url,
    toggle,
    enable,
    disable,
    adjustOffset,
    resetOffset,
    setTunerOpen,
  };
}
