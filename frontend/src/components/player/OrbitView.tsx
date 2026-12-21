import type { TFunction } from "i18next";
import { Star } from "lucide-react";
import {
  motion,
  useAnimationFrame,
  useMotionValue,
  useReducedMotion,
  useTransform,
} from "motion/react";
import { useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import type { MovieDetailFull } from "../../hooks/useMediaContent";
import { useOrbitRecommendations } from "../../hooks/useOrbitRecommendations";
import type { HomeMovie } from "../../lib/types";
import { yearOf } from "./format";

const EASE = [0.22, 1, 0.36, 1] as const;

/** One revolution every 150s — ambient drift, never a distraction. */
const DEG_PER_MS = 360 / 150_000;
const INNER_RADIUS = 158;
const OUTER_RADIUS = 240;
const INNER_SIZE = 92;
const OUTER_SIZE = 72;
const CENTER_SIZE = 148;
const STAGE = OUTER_RADIUS * 2 + OUTER_SIZE + 24;

/** Hover-card position classes, keyed by the outward direction on screen. */
const CARD_PLACEMENT = {
  bottom: "top-full left-1/2 mt-3 -translate-x-1/2",
  top: "bottom-full left-1/2 mb-3 -translate-x-1/2",
  right: "left-full top-1/2 ml-3 -translate-y-1/2",
  left: "right-full top-1/2 mr-3 -translate-y-1/2",
} as const;

const KNOWN_REASONS = new Set([
  "similar_now",
  "similar_taste",
  "because_you_watched",
  "new_for_you",
  "trending_now",
  "because_you_liked",
]);

/** reason_tag → short human label (i18n); falls back to the raw reason. */
export function orbitReasonLabel(t: TFunction, item: HomeMovie): string {
  if (item.reason_tag && KNOWN_REASONS.has(item.reason_tag)) {
    return t(`player.orbit.reasons.${item.reason_tag}`);
  }
  return item.reason || t("player.orbit.reasons.fallback");
}

interface Satellite {
  item: HomeMovie;
  x: number;
  y: number;
  size: number;
  angleDeg: number;
  ring: "inner" | "outer";
}

/**
 * Polar layout: satellites sorted by score, best half on the inner ring,
 * the rest on the outer ring (offset by half a step so rings interleave).
 */
function layoutSatellites(items: HomeMovie[]): Satellite[] {
  const sorted = [...items]
    .sort((a, b) => (b.score ?? 0) - (a.score ?? 0))
    .slice(0, 8);
  const innerCount =
    sorted.length <= 4 ? sorted.length : Math.ceil(sorted.length / 2);
  const inner = sorted.slice(0, innerCount);
  const outer = sorted.slice(innerCount);

  const place = (
    list: HomeMovie[],
    radius: number,
    size: number,
    offsetDeg: number,
    ring: "inner" | "outer",
  ): Satellite[] =>
    list.map((item, index) => {
      const angleDeg = offsetDeg + (360 / Math.max(list.length, 1)) * index;
      const rad = (angleDeg * Math.PI) / 180;
      return {
        item,
        ring,
        size,
        angleDeg,
        x: Math.cos(rad) * radius,
        y: Math.sin(rad) * radius,
      };
    });

  return [
    ...place(inner, INNER_RADIUS, INNER_SIZE, -90, "inner"),
    ...place(
      outer,
      OUTER_RADIUS,
      OUTER_SIZE,
      -90 + 180 / Math.max(outer.length, 1),
      "outer",
    ),
  ];
}

interface OrbitViewProps {
  movie: MovieDetailFull;
  onResume: () => void;
}

/**
 * Pause "Orbit": the current movie as a pulsing star in the center, its
 * related titles as satellites on two slow-rotating rings (inner ring =
 * higher score). Hover pauses the drift and reveals the "why" card; click
 * jumps straight into the satellite. Desktop only — below md it collapses
 * into a horizontal carousel of circular cards with the same reasons.
 */
export function OrbitView({ movie, onResume }: OrbitViewProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();

  const { data } = useOrbitRecommendations(movie.hash);
  const satellites = useMemo(() => layoutSatellites(data ?? []), [data]);

  const [hovered, setHovered] = useState<string | null>(null);
  const pausedRef = useRef(false);

  /* Orbital drift on a MotionValue: transform-only, zero React re-renders. */
  const angle = useMotionValue(0);
  useAnimationFrame((_, delta) => {
    if (reduceMotion || pausedRef.current) return;
    angle.set((angle.get() + delta * DEG_PER_MS) % 360);
  });
  const counterAngle = useTransform(angle, (value) => -value);

  if (satellites.length === 0) return null;

  const enterSatellite = (hash: string) => {
    pausedRef.current = true;
    setHovered(hash);
  };
  const leaveSatellite = () => {
    pausedRef.current = false;
    setHovered(null);
  };

  const satelliteAria = (item: HomeMovie) =>
    [
      item.title,
      yearOf(item.date) ? `(${yearOf(item.date)})` : null,
      `— ${orbitReasonLabel(t, item)}`,
    ]
      .filter(Boolean)
      .join(" ");

  /**
   * Place the hover card on the satellite's outward side so it never dives
   * under the center star. Screen direction = layout angle + frozen rotation
   * (drift is paused while hovering).
   */
  const cardPlacement = (sat: Satellite): keyof typeof CARD_PLACEMENT => {
    const rotation = reduceMotion ? 0 : angle.get();
    const dir = (((sat.angleDeg + rotation) % 360) + 360) % 360;
    const rad = (dir * Math.PI) / 180;
    const cos = Math.cos(rad);
    const sin = Math.sin(rad);
    if (Math.abs(cos) > Math.abs(sin)) return cos > 0 ? "right" : "left";
    return sin > 0 ? "bottom" : "top";
  };

  return (
    <>
      {/* ---- Desktop orbit ---- */}
      <div
        role="group"
        aria-label={t("player.orbit.heading")}
        className="pointer-events-none absolute inset-y-0 right-0 bottom-20 left-0 hidden items-center justify-center md:left-[320px] md:flex xl:left-0"
      >
        <div
          className="relative scale-[0.72] lg:scale-[0.85] xl:scale-100"
          style={{ width: STAGE, height: STAGE }}
        >
          {/* Rotating layer: orbital lines + satellites drift together */}
          <motion.div
            className="absolute inset-0"
            style={{ rotate: reduceMotion ? 0 : angle }}
          >
            <svg
              className="absolute inset-0 h-full w-full"
              viewBox={`0 0 ${STAGE} ${STAGE}`}
              aria-hidden="true"
            >
              <circle
                cx={STAGE / 2}
                cy={STAGE / 2}
                r={INNER_RADIUS}
                fill="none"
                stroke="rgba(157,140,255,0.22)"
                strokeWidth="1"
                strokeDasharray="3 9"
              />
              <circle
                cx={STAGE / 2}
                cy={STAGE / 2}
                r={OUTER_RADIUS}
                fill="none"
                stroke="rgba(237,239,247,0.12)"
                strokeWidth="1"
                strokeDasharray="2 11"
              />
            </svg>

            {satellites.map((sat, index) => (
              <motion.div
                key={sat.item.hash}
                className="absolute top-1/2 left-1/2"
                style={{
                  marginLeft: -sat.size / 2,
                  marginTop: -sat.size / 2,
                  zIndex: hovered === sat.item.hash ? 40 : 1,
                }}
                initial={
                  reduceMotion
                    ? { opacity: 0, x: sat.x, y: sat.y }
                    : { opacity: 0, x: 0, y: 0, scale: 0.15 }
                }
                animate={{ opacity: 1, x: sat.x, y: sat.y, scale: 1 }}
                transition={{
                  duration: reduceMotion ? 0.3 : 0.7,
                  ease: EASE,
                  delay: reduceMotion ? 0 : 0.12 + index * 0.07,
                }}
              >
                {/* Counter-rotation keeps posters + cards upright */}
                <motion.div
                  className="relative"
                  style={{ rotate: reduceMotion ? 0 : counterAngle }}
                >
                  <button
                    type="button"
                    data-orbit-satellite
                    aria-label={satelliteAria(sat.item)}
                    onMouseEnter={() => enterSatellite(sat.item.hash)}
                    onMouseLeave={leaveSatellite}
                    onFocus={() => enterSatellite(sat.item.hash)}
                    onBlur={leaveSatellite}
                    onClick={() => navigate(`/player/${sat.item.hash}`)}
                    className="pointer-events-auto block overflow-hidden rounded-full bg-surface ring-1 ring-white/15 transition-all duration-300 hover:scale-110 hover:ring-2 hover:ring-primary/80 hover:shadow-[0_0_36px_rgb(var(--primary-rgb)/0.55)] focus-visible:scale-110"
                    style={{ width: sat.size, height: sat.size }}
                  >
                    {sat.item.cover ? (
                      <img
                        src={sat.item.cover}
                        alt=""
                        draggable={false}
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <span className="flex h-full w-full items-center justify-center font-display text-lg font-bold text-primary-hi">
                        {sat.item.title?.charAt(0) ?? "?"}
                      </span>
                    )}
                  </button>

                  {hovered === sat.item.hash && (
                    <motion.div
                      initial={{ opacity: 0, scale: reduceMotion ? 1 : 0.94 }}
                      animate={{ opacity: 1, scale: 1 }}
                      transition={{ duration: 0.22, ease: EASE }}
                      className={`glass pointer-events-none absolute w-52 rounded-2xl p-3 shadow-[0_18px_50px_-12px_rgba(0,0,0,0.8)] ${CARD_PLACEMENT[cardPlacement(sat)]}`}
                    >
                      <p className="line-clamp-2 font-display text-sm font-semibold text-white">
                        {sat.item.title}
                      </p>
                      <p className="mt-1 flex items-center gap-2 text-xs text-text-muted">
                        {yearOf(sat.item.date) && (
                          <span>{yearOf(sat.item.date)}</span>
                        )}
                        {sat.item.tmdb_rating ? (
                          <span className="flex items-center gap-1">
                            <Star
                              size={11}
                              className="fill-amber-400 text-amber-400"
                              aria-hidden="true"
                            />
                            {sat.item.tmdb_rating.toFixed(1)}
                          </span>
                        ) : null}
                      </p>
                      <p className="mt-2 inline-block rounded-pill border border-primary/40 bg-primary/15 px-2.5 py-1 text-[11px] font-semibold text-primary-hi">
                        {orbitReasonLabel(t, sat.item)}
                      </p>
                    </motion.div>
                  )}
                </motion.div>
              </motion.div>
            ))}
          </motion.div>

          {/* Center star: the current movie — click to resume */}
          <motion.div
            className="absolute top-1/2 left-1/2"
            style={{
              marginLeft: -CENTER_SIZE / 2,
              marginTop: -CENTER_SIZE / 2,
              width: CENTER_SIZE,
              height: CENTER_SIZE,
            }}
            initial={reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.6 }}
            animate={{ opacity: 1, scale: 1 }}
            transition={{ duration: 0.5, ease: EASE }}
          >
            {reduceMotion ? (
              <span
                aria-hidden="true"
                className="bg-aurora absolute -inset-3 rounded-full opacity-40 blur-xl"
              />
            ) : (
              <motion.span
                aria-hidden="true"
                className="bg-aurora absolute -inset-3 rounded-full blur-xl"
                animate={{ opacity: [0.35, 0.75, 0.35], scale: [1, 1.14, 1] }}
                transition={{ duration: 3.4, repeat: Infinity, ease: "easeInOut" }}
              />
            )}
            <button
              type="button"
              data-orbit-center
              onClick={onResume}
              onMouseEnter={() => {
                pausedRef.current = true;
              }}
              onMouseLeave={() => {
                pausedRef.current = false;
              }}
              aria-label={t("player.orbit.resume")}
              className="pointer-events-auto relative block h-full w-full overflow-hidden rounded-full bg-surface ring-2 ring-white/25 transition-transform duration-300 hover:scale-105"
            >
              {(movie.cover || movie.backdrop) && (
                <img
                  src={movie.cover || movie.backdrop || undefined}
                  alt=""
                  draggable={false}
                  className="h-full w-full object-cover"
                />
              )}
            </button>
          </motion.div>
        </div>
      </div>

      {/* ---- Mobile: circular-card carousel with the same reasons ---- */}
      <div className="pointer-events-none absolute inset-x-0 bottom-36 flex flex-col items-center gap-3 px-4 md:hidden">
        <motion.h2
          initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: EASE }}
          className="font-display text-base font-semibold tracking-tight text-white/90"
        >
          {t("player.orbit.heading")}
        </motion.h2>
        <div className="no-scrollbar pointer-events-auto flex max-w-full gap-4 overflow-x-auto px-2 pb-1">
          {satellites.map((sat, index) => (
            <motion.button
              key={sat.item.hash}
              type="button"
              aria-label={satelliteAria(sat.item)}
              onClick={() => navigate(`/player/${sat.item.hash}`)}
              initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 18 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{
                duration: 0.4,
                ease: EASE,
                delay: reduceMotion ? 0 : index * 0.06,
              }}
              className="group flex w-28 shrink-0 flex-col items-center gap-2 text-center"
            >
              <span className="block h-24 w-24 overflow-hidden rounded-full bg-surface ring-1 ring-white/15 transition-all duration-300 group-active:scale-95">
                {sat.item.cover ? (
                  <img
                    src={sat.item.cover}
                    alt=""
                    loading="lazy"
                    draggable={false}
                    className="h-full w-full object-cover"
                  />
                ) : (
                  <span className="flex h-full w-full items-center justify-center font-display text-lg font-bold text-primary-hi">
                    {sat.item.title?.charAt(0) ?? "?"}
                  </span>
                )}
              </span>
              <span className="line-clamp-1 w-full text-xs font-semibold text-white">
                {sat.item.title}
              </span>
              <span className="line-clamp-1 rounded-pill border border-primary/40 bg-primary/15 px-2 py-0.5 text-[10px] font-semibold text-primary-hi">
                {orbitReasonLabel(t, sat.item)}
              </span>
            </motion.button>
          ))}
        </div>
      </div>
    </>
  );
}
