import { useEffect, useRef, useState } from "react";
import { Clapperboard, Volume2, VolumeX, Pause } from "lucide-react";
import type { HomeMovie } from "../lib/types";
import {
  hasUserInteracted,
  previewMuted,
  setPreviewMuted,
} from "../lib/interaction";
import { useCopy } from "./Lume";

export function economize() {
  const connection = (
    navigator as Navigator & {
      connection?: { saveData?: boolean; effectiveType?: string };
    }
  ).connection;
  return !!connection?.saveData || !!connection?.effectiveType?.includes("2g");
}

function midpointWindow(seconds: number) {
  const middle = (seconds * 2) / 3;
  return { from: Math.max(0, middle - 6), to: Math.min(seconds, middle + 6) };
}

/** Always leave the underlying art visible until the first seek has finished. */
export function Clip({
  item,
  delay = 3200,
  quiet = false,
}: {
  item: HomeMovie;
  delay?: number;
  quiet?: boolean;
}) {
  const copy = useCopy();
  const src =
    item.video || item.video_url || item.preview_episode?.media || item.media;
  const seconds = item.preview_episode?.duration || item.duration || 0;
  const ref = useRef<HTMLVideoElement>(null);
  const [visible, show] = useState(false);
  const [mode, change] = useState<"auto" | "on" | "off">("auto");
  const [ready, reveal] = useState(false);
  const [audible, audio] = useState(false);
  const [failed, fail] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    let intersects = false;
    const check = () => show(!document.hidden && intersects);
    const observer = new IntersectionObserver(
      ([e]) => {
        intersects = e.intersectionRatio >= 0.25;
        check();
      },
      { threshold: [0, 0.25] },
    );
    observer.observe(el);
    document.addEventListener("visibilitychange", check);
    return () => {
      observer.disconnect();
      document.removeEventListener("visibilitychange", check);
    };
  }, [src]);
  useEffect(() => {
    const el = ref.current;
    if (!src || !el || !visible || mode === "off") return;
    if (
      mode === "auto" &&
      (economize() || matchMedia("(prefers-reduced-motion: reduce)").matches)
    )
      return;
    let disposed = false,
      started = false;
    let hls: import("hls.js").default | undefined;
    let bounds = midpointWindow(seconds);
    const error = () => {
      if (!disposed) {
        fail(true);
        change("off");
      }
    };
    const play = async () => {
      if (disposed) return;
      el.volume = 0.36;
      el.muted = quiet || !hasUserInteracted() || previewMuted();
      try {
        await el.play();
      } catch {
        if (disposed) return;
        el.muted = true;
        try {
          await el.play();
        } catch {
          error();
          return;
        }
      }
      if (!disposed) audio(!el.muted);
    };
    const seek = () => {
      if (started || disposed) return;
      const length = Number.isFinite(el.duration) ? el.duration : seconds;
      if (!length) return;
      started = true;
      bounds = midpointWindow(length);
      el.currentTime = bounds.from;
      void play();
    };
    const loop = () => {
      if (!started || disposed) return;
      if (el.ended || el.currentTime >= bounds.to) {
        el.currentTime = bounds.from;
        if (el.paused) void play();
      }
    };
    const playing = () => {
      if (started && !disposed && !el.seeking) reveal(true);
    };
    const onCard = (event: Event) => {
      const active = (event as CustomEvent<boolean>).detail;
      if (active) el.pause();
      else if (started && !disposed && el.paused) void play();
    };
    let hovering = false;
    if (!quiet) window.addEventListener("lume:card-preview", onCard);
    const timer = window.setTimeout(
      async () => {
        if (quiet) {
          hovering = true;
          window.dispatchEvent(
            new CustomEvent("lume:card-preview", { detail: true }),
          );
        }
        fail(false);
        el.addEventListener("error", error);
        el.addEventListener("loadedmetadata", seek);
        el.addEventListener("durationchange", seek);
        el.addEventListener("timeupdate", loop);
        el.addEventListener("ended", loop);
        el.addEventListener("playing", playing);
        el.addEventListener("seeked", playing);
        const stream = /\.m3u8(?:$|\?|#)/i.test(src);
        if (stream && !el.canPlayType("application/vnd.apple.mpegurl")) {
          try {
            const { default: Hls } = await import("hls.js");
            if (disposed) return;
            if (!Hls.isSupported()) return error();
            hls = new Hls({
              startPosition: bounds.from,
              maxBufferLength: 14,
              maxMaxBufferLength: 18,
              capLevelToPlayerSize: true,
            });
            hls.on(Hls.Events.ERROR, (_, data) => {
              if (data.fatal) error();
            });
            hls.loadSource(src);
            hls.attachMedia(el);
          } catch {
            error();
          }
        } else {
          el.src = src;
          el.load();
        }
      },
      mode === "on" ? 0 : delay,
    );
    return () => {
      disposed = true;
      window.removeEventListener("lume:card-preview", onCard);
      if (hovering)
        window.dispatchEvent(
          new CustomEvent("lume:card-preview", { detail: false }),
        );
      clearTimeout(timer);
      el.removeEventListener("error", error);
      el.removeEventListener("loadedmetadata", seek);
      el.removeEventListener("durationchange", seek);
      el.removeEventListener("timeupdate", loop);
      el.removeEventListener("ended", loop);
      el.removeEventListener("playing", playing);
      el.removeEventListener("seeked", playing);
      hls?.destroy();
      el.pause();
      el.removeAttribute("src");
      el.load();
      reveal(false);
      audio(false);
    };
  }, [src, seconds, mode, quiet, delay, visible]);
  if (!src) return null;
  const label =
    ready || mode === "on"
      ? copy("Parar prévia", "Stop preview")
      : failed
        ? copy("Tentar novamente", "Retry")
        : copy("Prévia", "Preview");
  return (
    <>
      <video
        ref={ref}
        muted
        playsInline
        preload="metadata"
        aria-hidden="true"
        tabIndex={-1}
        className="lume-clip"
        data-playing={ready}
      />
      {!quiet && (
        <div className="preview-switch">
          <button
            className="jf-round"
            aria-label={label}
            title={label}
            onClick={() => change(ready || mode === "on" ? "off" : "on")}
          >
            {ready || mode === "on" ? (
              <Pause size={16} fill="currentColor" />
            ) : (
              <>
                <Clapperboard size={16} />
                {label}
              </>
            )}
          </button>
          {ready && (
            <button
              className="jf-round"
              aria-label={
                audible
                  ? copy("Silenciar prévia", "Mute preview")
                  : copy("Ativar som da prévia", "Unmute preview")
              }
              onClick={() => {
                if (!ref.current) return;
                ref.current.muted = audible;
                setPreviewMuted(audible);
                audio(!audible);
              }}
            >
              {audible ? <Volume2 size={18} /> : <VolumeX size={18} />}
            </button>
          )}
        </div>
      )}
    </>
  );
}
