import { useParams } from "react-router";
import { useScreening } from "../../lib/experience";
import {
  PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import { clamp, formatTime } from "./format";
import { SeekPreview } from "./SeekPreview";

interface ProgressBarProps {
  currentTime: number;
  duration: number;
  /** 0–100. */
  bufferedPct: number;
  onSeek: (time: number) => void;
  onPin: (value: boolean) => void;
  /** Progressive fallback when no sprite is available. */
  previewSrc?: string | null;
}

/**
 * Timeline: buffered track, aurora played fill with glow, glass hover
 * tooltip with the target time, drag scrubbing with live seeking.
 */
export function ProgressBar({
  currentTime,
  duration,
  bufferedPct,
  onSeek,
  previewSrc,
  onPin,
}: ProgressBarProps) {
  const { t } = useTranslation();
  const { hash = "" } = useParams();
  const sheet = useScreening(hash).data?.storyboard;
  const inset = previewSrc || sheet ? 108 : 24;

  const barRef = useRef<HTMLDivElement>(null);
  const [hover, setHover] = useState<{ x: number; time: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  const previewing = hover !== null;
  useEffect(() => {
    if (!previewing) return;
    onPin(true);
    return () => onPin(false);
  }, [previewing, onPin]);
  const pointAt = useCallback(
    (clientX: number) => {
      const el = barRef.current;
      if (!el || !duration) return null;
      const rect = el.getBoundingClientRect();
      const ratio = clamp((clientX - rect.left) / rect.width, 0, 1);
      return { x: ratio * rect.width, time: ratio * duration };
    },
    [duration],
  );

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    const point = pointAt(event.clientX);
    if (!point) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
    setHover(point);
    onSeek(point.time);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    const point = pointAt(event.clientX);
    if (!point) return;
    setHover(point);
    if (dragging) onSeek(point.time);
  };

  const endDrag = (event: ReactPointerEvent<HTMLDivElement>) => {
    setDragging(false);
    if (event.pointerType !== "mouse" || !event.currentTarget.matches(":hover"))
      setHover(null);
  };

  const playedPct = duration ? (currentTime / duration) * 100 : 0;

  return (
    <div
      ref={barRef}
      role="slider"
      aria-label={t("player.seek")}
      aria-valuemin={0}
      aria-valuemax={Math.max(0, Math.floor(duration))}
      aria-valuenow={Math.floor(currentTime)}
      aria-valuetext={`${formatTime(currentTime)} / ${formatTime(duration)}`}
      tabIndex={0}
      className="group/bar relative flex h-8 w-full cursor-pointer touch-none items-center"
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={endDrag}
      onPointerCancel={endDrag}
      onPointerLeave={() => {
        if (!dragging) setHover(null);
      }}
    >
      {/* Track */}
      <div className="relative h-[5px] w-full rounded-full bg-white/15 transition-[height] duration-150 group-hover/bar:h-[7px]">
        <div
          className="absolute inset-y-0 left-0 rounded-full bg-white/25"
          style={{ width: `${clamp(bufferedPct, 0, 100)}%` }}
        />
        <div
          className="bg-aurora absolute inset-y-0 left-0 rounded-full shadow-[0_0_14px_rgb(var(--primary-rgb)/0.6)]"
          style={{ width: `${clamp(playedPct, 0, 100)}%` }}
        />
      </div>

      {/* Thumb */}
      <div
        className={`pointer-events-none absolute top-1/2 h-3.5 w-3.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white shadow-[0_0_12px_rgb(var(--primary-rgb)/0.9)] ring-2 ring-[rgb(var(--primary-rgb)/0.45)] transition-transform duration-150 ${
          dragging
            ? "scale-125"
            : "scale-0 group-hover/bar:scale-100 group-focus-visible/bar:scale-100"
        }`}
        style={{ left: `${clamp(playedPct, 0, 100)}%` }}
      />

      {/* Hover / scrub preview: live frame thumbnail + time */}
      {duration > 0 && (
        <div
          className="pointer-events-none absolute bottom-full mb-2 flex -translate-x-1/2 flex-col items-center gap-1.5"
          style={{
            visibility: hover ? "visible" : "hidden",
            left: clamp(
              hover?.x ?? 0,
              inset,
              (barRef.current?.clientWidth ?? 48) - inset,
            ),
          }}
        >
          <SeekPreview
            src={previewSrc}
            sheet={sheet}
            duration={duration}
            time={hover?.time}
          />
          <span className="glass rounded-lg px-2 py-1 text-xs font-semibold tabular-nums">
            {formatTime(hover?.time ?? 0)}
          </span>
        </div>
      )}
    </div>
  );
}
