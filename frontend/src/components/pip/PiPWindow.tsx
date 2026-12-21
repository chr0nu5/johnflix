import { useHls } from "../../hooks/useHls";
import { Maximize2, Move, Pause, Play, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { usePiP } from "./PiPProvider";

const WIDTH = 400;
const HEIGHT = 260;
const MARGIN = 16;
const CONTROLS_HIDE_MS = 2000;
const SYNC_INTERVAL_MS = 1000;

/** Floating, draggable mini player. Rendered above the router. */
export function PiPWindow() {
  const { pipMovie, deactivate, update } = usePiP();
  const { t } = useTranslation();
  const navigate = useNavigate();

  const videoRef = useRef<HTMLVideoElement>(null);
  useHls(videoRef, pipMovie?.media || undefined);
  const dragOffset = useRef<{ x: number; y: number } | null>(null);
  const hideTimer = useRef<number | null>(null);

  const [position, setPosition] = useState(() => ({
    x: Math.max(MARGIN, window.innerWidth - WIDTH - MARGIN),
    y: Math.max(MARGIN, window.innerHeight - HEIGHT - MARGIN * 5),
  }));
  const [showControls, setShowControls] = useState(true);
  const [playing, setPlaying] = useState(pipMovie?.isPlaying ?? false);

  /* Seed the element with the position the full player was at. */
  useEffect(() => {
    const video = videoRef.current;
    if (!video || !pipMovie) return;
    const resume = () => {
      video.currentTime = pipMovie.currentTime || 0;
      video.volume = pipMovie.volume ?? 1;
      video.playbackRate = pipMovie.playbackRate ?? 1;
      if (pipMovie.isPlaying) void video.play().catch(() => setPlaying(false));
    };
    if (video.readyState >= 1) resume();
    else video.addEventListener("loadedmetadata", resume, { once: true });
    return () => video.removeEventListener("loadedmetadata", resume);
    // Only on mount / when the tracked title changes.
  }, [pipMovie?.hash]); // eslint-disable-line react-hooks/exhaustive-deps

  /* Mirror playback position back into the context once a second so the
   * full player can resume exactly where the mini player stopped. */
  useEffect(() => {
    if (!pipMovie) return;
    const handle = window.setInterval(() => {
      const video = videoRef.current;
      if (!video || video.readyState < 1) return;
      update({
        currentTime: video.currentTime,
        isPlaying: !video.paused,
        volume: video.volume,
        playbackRate: video.playbackRate,
      });
    }, SYNC_INTERVAL_MS);
    return () => window.clearInterval(handle);
  }, [pipMovie, update]);

  const scheduleHide = useCallback(() => {
    if (hideTimer.current) window.clearTimeout(hideTimer.current);
    setShowControls(true);
    hideTimer.current = window.setTimeout(
      () => setShowControls(false),
      CONTROLS_HIDE_MS,
    );
  }, []);

  useEffect(() => {
    scheduleHide();
    return () => {
      if (hideTimer.current) window.clearTimeout(hideTimer.current);
    };
  }, [scheduleHide]);

  const togglePlay = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      void video.play();
      setPlaying(true);
    } else {
      video.pause();
      setPlaying(false);
    }
    scheduleHide();
  }, [scheduleHide]);

  /* Space toggles playback while the mini player is up. */
  useEffect(() => {
    if (!pipMovie) return;
    const onKey = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable)
      ) {
        return;
      }
      if (event.code === "Space") {
        event.preventDefault();
        togglePlay();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [pipMovie, togglePlay]);

  /* Drag, clamped to the viewport. */
  useEffect(() => {
    const onMove = (event: MouseEvent) => {
      if (!dragOffset.current) return;
      const x = Math.min(
        Math.max(MARGIN, event.clientX - dragOffset.current.x),
        window.innerWidth - WIDTH - MARGIN,
      );
      const y = Math.min(
        Math.max(MARGIN, event.clientY - dragOffset.current.y),
        window.innerHeight - HEIGHT - MARGIN,
      );
      setPosition({ x, y });
    };
    const onUp = () => {
      dragOffset.current = null;
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, []);

  if (!pipMovie) return null;

  const expand = () => {
    const target = `/player/${pipMovie.hash}`;
    deactivate();
    navigate(target, {state:{continuing:true}});
  };

  return (
    <div
      className="mini-screen glass fixed z-[65] overflow-hidden rounded-xl border shadow-2xl"
      style={{
        left: position.x,
        top: position.y,
        width: WIDTH,
        borderColor: "var(--color-border)",
      }}
      onMouseMove={scheduleHide}
      onMouseLeave={() => setShowControls(false)}
    >
      <video
        ref={videoRef}
        className="block w-full bg-black"
        style={{ height: HEIGHT - 36 }}
        playsInline
        onClick={togglePlay}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
      />

      <div
        className="flex items-center gap-2 px-2 py-1.5"
        style={{ opacity: showControls ? 1 : 0.35, transition: "opacity 200ms" }}
      >
        <button
          type="button"
          className="cursor-grab p-1 text-[var(--color-text-muted)]"
          onMouseDown={(event) => {
            dragOffset.current = {
              x: event.clientX - position.x,
              y: event.clientY - position.y,
            };
          }}
          aria-label={t("player.pip.move")}
        >
          <Move size={14} />
        </button>
        <button
          type="button"
          onClick={togglePlay}
          className="p-1"
          aria-label={playing ? t("player.pause") : t("player.play")}
        >
          {playing ? <Pause size={15} /> : <Play size={15} />}
        </button>
        <span className="flex-1 truncate text-xs">{pipMovie.title}</span>
        <button
          type="button"
          onClick={expand}
          className="p-1"
          aria-label={t("player.pip.expand")}
        >
          <Maximize2 size={14} />
        </button>
        <button
          type="button"
          onClick={deactivate}
          className="p-1"
          aria-label={t("common.close")}
        >
          <X size={15} />
        </button>
      </div>
    </div>
  );
}
