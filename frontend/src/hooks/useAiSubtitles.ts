import { useCallback, useEffect, useRef, useState } from "react";

import { apiClient } from "../lib/api";
import type { PlayerContent } from "./useMediaContent";
import type { SubtitleCue } from "./useSubtitles";

export type AiSubtitleStatus =
  | "pending"
  | "processing"
  | "completed"
  | "failed";

interface RealtimeSubtitleApiResponse {
  status:
    | "pending"
    | "queued"
    | "processing"
    | "completed"
    | "failed"
    | "already_processing"
    | "reused_existing";
  track_status?: "pending" | "processing" | "completed" | "failed";
  track_id?: number | null;
  progress: number;
  language: string;
  source_type?: "existing_subtitle" | "ai_generated" | null;
  cues: Array<{ start: number; end: number; text: string }>;
  error: string;
  total_chunks: number;
  processed_chunks: number;
  duration: number;
  task_id?: string | null;
  reuse_available?: boolean;
  generation_available?: boolean;
}

const POLL_INTERVAL_MS = 5000;

function normalizeStatus(
  response: RealtimeSubtitleApiResponse,
): AiSubtitleStatus {
  const normalized =
    response.track_status ||
    (response.status === "queued" || response.status === "already_processing"
      ? "processing"
      : response.status === "reused_existing"
        ? "completed"
        : response.status);
  return normalized === "pending" ||
    normalized === "processing" ||
    normalized === "completed" ||
    normalized === "failed"
    ? normalized
    : "pending";
}

/**
 * Realtime AI subtitles (admin only). GET/POST
 * /movies|episodes/:hash/subtitle-realtime/ with 5s re-poll while the track
 * is pending/processing. Also listens for the global Astra command
 * `astra:enable-ai-subtitles` (detail.language, default "pt").
 */
export function useAiSubtitles({
  content,
  isAdmin,
  onEnabled,
}: {
  content: PlayerContent | null;
  isAdmin: boolean;
  /** Called when AI subtitles get enabled — turn conflicting tracks off. */
  onEnabled?: () => void;
}) {
  const [cues, setCues] = useState<SubtitleCue[]>([]);
  const [enabled, setEnabled] = useState(false);
  const [language, setLanguage] = useState("pt");
  const [status, setStatus] = useState<{
    status: AiSubtitleStatus;
    progress: number;
  }>({ status: "pending", progress: 0 });

  const contentRef = useRef(content);
  contentRef.current = content;
  const adminRef = useRef(isAdmin);
  adminRef.current = isAdmin;
  const onEnabledRef = useRef(onEnabled);
  onEnabledRef.current = onEnabled;
  const [plan, setPlan] = useState<"reuse" | "paid" | "unavailable" | null>(
    null,
  );
  const generation = useRef(0);
  const enabledRef = useRef(false);
  const languageRef = useRef("pt");
  const pollRef = useRef<number | undefined>(undefined);

  const clearPoll = useCallback(() => {
    if (pollRef.current) {
      window.clearTimeout(pollRef.current);
      pollRef.current = undefined;
    }
  }, []);

  const endpointFor = useCallback((current: PlayerContent | null) => {
    if (!current) return null;
    const base = current.type === "movie" ? "movies" : "episodes";
    return `/${base}/${current.data.hash}/subtitle-realtime/`;
  }, []);

  const applyResponse = useCallback(
    (response: RealtimeSubtitleApiResponse): AiSubtitleStatus => {
      const normalized = normalizeStatus(response);
      setStatus({ status: normalized, progress: response.progress || 0 });
      if (response.cues && response.cues.length > 0) {
        setCues(
          response.cues.map((cue) => ({
            startTime: cue.start,
            endTime: cue.end,
            text: cue.text,
          })),
        );
      }
      return normalized;
    },
    [],
  );

  const requestTrack = useCallback(
    async function requestTrack(
      requested: string,
      token: number,
      start = false,
      inspect = false,
      reuseOnly = false,
    ) {
      const endpoint = endpointFor(contentRef.current);
      if (!endpoint || token !== generation.current || !enabledRef.current)
        return;
      try {
        const response = start
          ? await apiClient.post<RealtimeSubtitleApiResponse>(endpoint, {
              language: requested,
              reuse_only: reuseOnly,
            })
          : await apiClient.get<RealtimeSubtitleApiResponse>(endpoint, {
              language: requested,
            });
        if (token !== generation.current || !enabledRef.current) return;
        if (
          inspect &&
          (!response.track_id || response.track_status === "failed")
        ) {
          setPlan(
            response.reuse_available
              ? "reuse"
              : response.generation_available
                ? "paid"
                : "unavailable",
          );
          return;
        }
        const normalized = applyResponse(response);
        if (normalized === "completed" && response.cues.length)
          onEnabledRef.current?.();
        if (normalized === "pending" || normalized === "processing") {
          clearPoll();
          pollRef.current = window.setTimeout(
            () => {
              void requestTrack(requested, token);
            },
            document.hidden ? 30000 : POLL_INTERVAL_MS,
          );
        }
      } catch {
        if (token === generation.current)
          setStatus({ status: "failed", progress: 0 });
      }
    },
    [applyResponse, clearPoll, endpointFor],
  );

  /* Reset on content switch. */
  const contentHash = content?.data.hash;
  useEffect(() => {
    generation.current++;
    clearPoll();
    setPlan(null);
    setCues([]);
    setStatus({ status: "pending", progress: 0 });
    setEnabled(false);
    enabledRef.current = false;
  }, [clearPoll, contentHash]);

  const enableWithLanguage = useCallback(
    (requestedLanguage: string) => {
      languageRef.current = requestedLanguage;
      setLanguage(requestedLanguage);
      enabledRef.current = true;
      setEnabled(true);
      setPlan(null);
      clearPoll();
      setCues([]);
      setStatus({ status: "pending", progress: 0 });
      void requestTrack(requestedLanguage, ++generation.current, false, true);
    },
    [clearPoll, requestTrack],
  );

  const toggle = useCallback(() => {
    if (!adminRef.current) return;
    if (enabledRef.current) {
      setPlan(null);
      enabledRef.current = false;
      setEnabled(false);
      generation.current++;
      clearPoll();
      return;
    }
    enableWithLanguage(languageRef.current);
  }, [clearPoll, enableWithLanguage]);

  /* Astra Agent command bridge. */
  useEffect(() => {
    const handler = (event: Event) => {
      const detail = (event as CustomEvent<{ language?: string }>).detail;
      const requestedLanguage =
        typeof detail?.language === "string"
          ? detail.language.toLowerCase()
          : "pt";
      if (!adminRef.current) {
        console.warn("AI subtitles can only be triggered by admins.");
        setStatus({ status: "failed", progress: 0 });
        return;
      }
      enableWithLanguage(requestedLanguage);
    };

    window.addEventListener("astra:enable-ai-subtitles", handler);
    return () => {
      generation.current++;
      window.removeEventListener("astra:enable-ai-subtitles", handler);
      clearPoll();
    };
  }, [clearPoll, enableWithLanguage]);

  const confirm = () => {
    if (!adminRef.current || !plan || plan === "unavailable") return;
    setPlan(null);
    void requestTrack(
      languageRef.current,
      ++generation.current,
      true,
      false,
      plan === "reuse",
    );
  };
  return {
    cues,
    enabled,
    language,
    status,
    toggle,
    plan,
    confirm,
    enableWithLanguage,
  };
}
