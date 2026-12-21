import { Volume1, Volume2, VolumeX } from "lucide-react";
import { PointerEvent as ReactPointerEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { CtrlButton } from "./CtrlButton";
import { clamp } from "./format";

interface VolumeControlProps {
  volume: number;
  onChange: (volume: number) => void;
  onToggleMute: () => void;
}

/** Mute button + horizontal aurora slider that expands on hover/focus. */
export function VolumeControl({
  volume,
  onChange,
  onToggleMute,
}: VolumeControlProps) {
  const { t } = useTranslation();
  const trackRef = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);

  const valueAt = (clientX: number) => {
    const el = trackRef.current;
    if (!el) return null;
    const rect = el.getBoundingClientRect();
    return clamp((clientX - rect.left) / rect.width, 0, 1);
  };

  const onPointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    setDragging(true);
    const value = valueAt(event.clientX);
    if (value !== null) onChange(value);
  };

  const onPointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (!dragging) return;
    const value = valueAt(event.clientX);
    if (value !== null) onChange(value);
  };

  const icon =
    volume === 0 ? (
      <VolumeX size={20} aria-hidden="true" />
    ) : volume < 0.5 ? (
      <Volume1 size={20} aria-hidden="true" />
    ) : (
      <Volume2 size={20} aria-hidden="true" />
    );

  const pct = clamp(volume, 0, 1) * 100;

  return (
    <div className="group/vol flex items-center">
      <CtrlButton
        label={volume === 0 ? t("player.unmute") : t("player.mute")}
        onClick={onToggleMute}
        active={volume === 0}
      >
        {icon}
      </CtrlButton>
      <div
        className={`overflow-hidden transition-all duration-300 ease-out group-focus-within/vol:w-24 group-focus-within/vol:opacity-100 group-hover/vol:w-24 group-hover/vol:opacity-100 ${
          dragging ? "w-24 opacity-100" : "w-0 opacity-0"
        }`}
      >
        <div
          ref={trackRef}
          role="slider"
          aria-label={t("player.volume")}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(pct)}
          tabIndex={0}
          className="relative mx-2 flex h-7 w-20 cursor-pointer touch-none items-center"
          onPointerDown={onPointerDown}
          onPointerMove={onPointerMove}
          onPointerUp={() => setDragging(false)}
          onPointerCancel={() => setDragging(false)}
        >
          <div className="relative h-1 w-full rounded-full bg-white/20">
            <div
              className="bg-aurora absolute inset-y-0 left-0 rounded-full"
              style={{ width: `${pct}%` }}
            />
            <div
              className="absolute top-1/2 h-3 w-3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white shadow-[0_0_8px_rgb(var(--primary-rgb)/0.85)]"
              style={{ left: `${pct}%` }}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
