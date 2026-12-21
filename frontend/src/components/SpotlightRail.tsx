import { Clip } from "./Clip";
import { catalogCopy } from "../lib/catalogCopy";
import { ChevronLeft, ChevronRight, Play } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";

import type { HomeMovie } from "../lib/types";
import { brighten, dominantColor, rgbCss, type RGB } from "../lib/palette";
import { playTarget, yearOf } from "../lib/utils";
import { Tilt } from "./Tilt";
import { MediaCard } from "./MediaCard";

/** Alternate landscape features and portrait covers in groups of four. */
export function SpotlightRail({
  title,
  items,
  seeAllTo,
  total,
}: {
  title: string;
  items: HomeMovie[];
  seeAllTo?: string;
  total?: number;
}) {
  const { t } = useTranslation();
  const scrollerRef = useRef<HTMLUListElement>(null);
  const [canBack, setCanBack] = useState(false);
  const [canForward, setCanForward] = useState(false);

  const updateArrows = useCallback(() => {
    const el = scrollerRef.current;
    if (!el) return;
    setCanBack(el.scrollLeft > 24);
    setCanForward(el.scrollLeft + el.clientWidth < el.scrollWidth - 24);
  }, []);

  useEffect(() => {
    updateArrows();
    const el = scrollerRef.current;
    if (!el) return;
    el.addEventListener("scroll", updateArrows, { passive: true });
    window.addEventListener("resize", updateArrows);
    return () => {
      el.removeEventListener("scroll", updateArrows);
      window.removeEventListener("resize", updateArrows);
    };
  }, [updateArrows, items.length]);

  const nudge = (direction: 1 | -1) => {
    const el = scrollerRef.current;
    if (!el) return;
    el.scrollBy({ left: direction * el.clientWidth * 0.9, behavior: "smooth" });
  };

  if (!items.length) return null;

  return (
    <section className="feature-row group/rail relative mb-16">
      <div className="mb-5 flex items-baseline justify-between gap-4 px-[3vw]">
        <h2 className="font-display text-2xl font-bold tracking-tight md:text-3xl">
          {title}
        </h2>
        {seeAllTo ? (
          <Link
            to={seeAllTo}
            className="inline-flex shrink-0 items-center gap-1 text-sm font-medium text-text-muted transition hover:text-primary-hi"
          >
            {total
              ? t("common.seeAllTotal", { count: total })
              : t("common.seeAll")}
            <ChevronRight size={15} aria-hidden="true" />
          </Link>
        ) : null}
      </div>

      <div className="relative">
        <ul
          ref={scrollerRef}
          /* Room for tilt + halo: the scroller clips vertically, so pad it
           * and compensate with negative margins. */
          className="no-scrollbar -my-8 flex snap-x gap-7 overflow-x-auto scroll-px-[3vw] px-[3vw] py-11"
        >
          {items.map((item, i) =>
            i % 4 === 0 || !item.cover ? (
              <SpotlightCard key={item.hash} item={item} />
            ) : (
              <li className="insert snap-start" key={item.hash}>
                <MediaCard item={item} />
              </li>
            ),
          )}
        </ul>

        {canBack ? (
          <button
            type="button"
            onClick={() => nudge(-1)}
            aria-label={t("common.back")}
            className="glass absolute left-[1vw] top-1/2 z-10 hidden -translate-y-1/2 rounded-full p-3.5 text-text opacity-0 transition hover:text-primary-hi group-hover/rail:opacity-100 md:grid"
          >
            <ChevronLeft size={24} aria-hidden="true" />
          </button>
        ) : null}
        {canForward ? (
          <button
            type="button"
            onClick={() => nudge(1)}
            aria-label={t("common.seeAll")}
            className="glass absolute right-[1vw] top-1/2 z-10 hidden -translate-y-1/2 rounded-full p-3.5 text-text opacity-0 transition hover:text-primary-hi group-hover/rail:opacity-100 md:grid"
          >
            <ChevronRight size={24} aria-hidden="true" />
          </button>
        ) : null}
      </div>
    </section>
  );
}

function SpotlightCard({ item }: { item: HomeMovie }) {
  const { t, i18n } = useTranslation();
  const art = item.backdrop || item.cover;
  const year = yearOf(item.date);
  const [preview, setPreview] = useState(false);
  const [halo, setHalo] = useState<RGB | null>(null);

  // Let lazy image loading decide when a still is near the viewport.
  const sample = () => {
    if (!halo)
      void dominantColor(art).then((color) => setHalo(brighten(color)));
  };

  return (
    <li
      onPointerEnter={(e) => {
        if (e.pointerType === "mouse") setPreview(true);
      }}
      onPointerLeave={() => setPreview(false)}
      onFocus={() => setPreview(true)}
      onBlur={() => setPreview(false)}
      className="lead-shot w-[min(78vw,380px)] shrink-0 snap-start sm:w-[min(60vw,480px)] xl:w-[min(38vw,620px)]"
    >
      <Link to={playTarget(item)} className="group block outline-none">
        <Tilt max={5} className="relative">
          {/* Ambient halo in the artwork's own color */}
          <div
            aria-hidden="true"
            className="absolute -inset-3 rounded-[26px] opacity-0 blur-2xl transition-opacity duration-500 group-hover:opacity-60"
            style={{
              background: halo
                ? `radial-gradient(60% 60% at 50% 60%, ${rgbCss(halo, 0.55)}, transparent 75%)`
                : undefined,
            }}
          />

          <div className="tile aspect-video w-full">
            {art ? (
              <img
                src={art}
                onLoad={sample}
                alt={item.title || ""}
                loading="lazy"
                className="h-full w-full object-cover transition duration-700 group-hover:scale-[1.06]"
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-surface to-bg-elevated font-display text-xl text-text-muted">
                {item.title}
              </div>
            )}
            {preview && <Clip item={item} quiet delay={900} />}
            <div className="tile-sheen" aria-hidden="true" />

            {/* Permanent floor scrim with title treatment */}
            <div
              className="absolute inset-x-0 bottom-0 px-6 pb-5 pt-20"
              style={{
                background:
                  "linear-gradient(to top, rgb(0 0 0 / 0.88) 20%, transparent)",
              }}
            >
              {(item.reason || item.deck_reason) && (
                <span
                  className="mb-2 inline-block rounded-pill px-3 py-1 text-[11px] font-semibold"
                  style={{
                    background: halo
                      ? rgbCss(halo, 0.22)
                      : "rgb(var(--primary-rgb) / 0.22)",
                    color: halo
                      ? rgbCss(brighten(halo, 190))
                      : "var(--color-primary-hi)",
                    border: `1px solid ${halo ? rgbCss(halo, 0.4) : "rgb(var(--primary-rgb) / 0.4)"}`,
                  }}
                >
                  {catalogCopy(
                    item.reason || item.deck_reason || "",
                    i18n.language,
                  )}
                </span>
              )}
              <h3 className="font-display text-xl font-bold leading-tight md:text-2xl">
                {item.title}
              </h3>
              <p className="mt-1 flex items-center gap-2 text-[13px] text-text-muted">
                {year ? <span>{year}</span> : null}
                {typeof item.tmdb_rating === "number" &&
                item.tmdb_rating > 0 ? (
                  <span>
                    <span className="text-primary-hi">★</span>{" "}
                    {item.tmdb_rating.toFixed(1)}
                  </span>
                ) : null}
                {item.duration ? (
                  <span>{Math.round(item.duration / 60)} min</span>
                ) : null}
              </p>

              {/* Synopsis + play reveal */}
              <div className="grid grid-rows-[0fr] transition-[grid-template-rows] duration-500 group-hover:grid-rows-[1fr]">
                <div className="overflow-hidden">
                  {item.description ? (
                    <p className="mt-2 line-clamp-2 max-w-xl text-[13px] leading-relaxed text-text-muted">
                      {item.description}
                    </p>
                  ) : null}
                  <span className="bg-aurora mt-3 inline-flex items-center gap-2 rounded-pill px-5 py-2 text-sm font-semibold text-white shadow-glow">
                    <Play size={14} fill="currentColor" aria-hidden="true" />
                    {t("common.play")}
                  </span>
                </div>
              </div>
            </div>

            {item.progress?.time && item.duration ? (
              <div className="absolute inset-x-0 bottom-0 h-[5px] bg-black/60">
                <div
                  className="h-full bg-aurora"
                  style={{
                    width: `${Math.min((item.progress.time / item.duration) * 100, 100)}%`,
                  }}
                />
              </div>
            ) : null}
          </div>
        </Tilt>
      </Link>
    </li>
  );
}
