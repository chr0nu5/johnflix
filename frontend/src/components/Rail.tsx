import { ChevronLeft, ChevronRight } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";

import type { HomeMovie } from "../lib/types";
import { MediaCard } from "./MediaCard";

/**
 * Apple TV-scale artwork shelf: large tiles, edge-to-edge scroll with 3vw
 * gutters, hover arrows on desktop, big shelf title with "see all → total".
 */
export function Rail({
  title,
  items,
  seeAllTo,
  total,
  headerAction,
  itemAction,
}: {
  title: string;
  items: HomeMovie[];
  seeAllTo?: string;
  total?: number;
  /** Extra controls rendered next to the shelf title (e.g. rename/delete). */
  headerAction?: React.ReactNode;
  /** Per-card overlay control (e.g. remove-from-playlist). */
  itemAction?: (item: HomeMovie) => React.ReactNode;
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
    el.scrollBy({ left: direction * el.clientWidth * 0.85, behavior: "smooth" });
  };

  if (!items.length) {
    return null;
  }

  return (
    <section className="group/rail relative mb-14">
      <div className="mb-4 flex items-baseline justify-between gap-4 px-[3vw]">
        <div className="flex min-w-0 items-center gap-3">
          <h2 className="truncate font-display text-2xl font-bold tracking-tight md:text-[1.75rem]">
            {title}
          </h2>
          {headerAction}
        </div>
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
          /* overflow-x:auto also clips vertically, so give the lift/glow
           * breathing room inside the scroller and pull it back with
           * negative margins to keep the section rhythm. */
          className="no-scrollbar -my-8 flex snap-x gap-5 overflow-x-auto scroll-px-[3vw] px-[3vw] py-10"
        >
          {items.map((item) => (
            <li
              key={item.hash}
              className="group/item relative w-[168px] shrink-0 snap-start sm:w-[196px] lg:w-[224px] 2xl:w-[248px]"
            >
              <MediaCard item={item} />
              {itemAction ? (
                <div className="absolute left-2 top-2 z-10 opacity-100 transition-opacity duration-200 md:opacity-0 md:focus-within:opacity-100 md:group-hover/item:opacity-100">
                  {itemAction(item)}
                </div>
              ) : null}
            </li>
          ))}
        </ul>

        {/* Edge fades */}
        <div
          className="pointer-events-none absolute inset-y-0 left-0 w-[3vw] transition-opacity duration-300"
          style={{
            background: "linear-gradient(to right, var(--color-bg), transparent)",
            opacity: canBack ? 1 : 0,
          }}
          aria-hidden="true"
        />
        <div
          className="pointer-events-none absolute inset-y-0 right-0 w-[6vw] transition-opacity duration-300"
          style={{
            background: "linear-gradient(to left, var(--color-bg), transparent)",
            opacity: canForward ? 1 : 0,
          }}
          aria-hidden="true"
        />

        {/* Desktop arrows */}
        {canBack ? (
          <button
            type="button"
            onClick={() => nudge(-1)}
            aria-label={t("common.back")}
            className="glass absolute left-[1vw] top-1/2 z-10 hidden -translate-y-1/2 rounded-full p-3 text-text opacity-0 transition hover:text-primary-hi group-hover/rail:opacity-100 md:grid"
          >
            <ChevronLeft size={22} aria-hidden="true" />
          </button>
        ) : null}
        {canForward ? (
          <button
            type="button"
            onClick={() => nudge(1)}
            aria-label={t("common.seeAll")}
            className="glass absolute right-[1vw] top-1/2 z-10 hidden -translate-y-1/2 rounded-full p-3 text-text opacity-0 transition hover:text-primary-hi group-hover/rail:opacity-100 md:grid"
          >
            <ChevronRight size={22} aria-hidden="true" />
          </button>
        ) : null}
      </div>
    </section>
  );
}
