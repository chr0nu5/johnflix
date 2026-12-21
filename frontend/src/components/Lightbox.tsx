import { ChevronLeft, ChevronRight, X } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import type { PhotoItem } from "../lib/types";

const EASE = [0.22, 1, 0.36, 1] as const;
const SWIPE_THRESHOLD_PX = 56;

/**
 * In-app photo lightbox (NOVA design): full-screen glass viewer with
 * arrow/keyboard/swipe navigation, close button, a thumbnail filmstrip
 * showing where you are, and soft open/close/switch animations.
 */
export function Lightbox({
  photos,
  index,
  onNavigate,
  onClose,
}: {
  photos: PhotoItem[];
  /** null = closed. */
  index: number | null;
  onNavigate: (index: number) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();
  const open = index !== null && index >= 0 && index < photos.length;

  /* Direction of the last move, drives the slide-in side. */
  const [direction, setDirection] = useState(0);
  const thumbRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const pointerStartX = useRef<number | null>(null);

  const go = useCallback(
    (delta: number) => {
      if (index === null || photos.length === 0) return;
      const next = (index + delta + photos.length) % photos.length;
      setDirection(delta);
      onNavigate(next);
    },
    [index, photos.length, onNavigate],
  );

  /* Keyboard: ← → navigate, Esc closes. */
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
      else if (event.key === "ArrowLeft") go(-1);
      else if (event.key === "ArrowRight") go(1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, go, onClose]);

  /* Lock page scroll while open. */
  useEffect(() => {
    if (!open) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [open]);

  /* Keep the active thumbnail in view. */
  useEffect(() => {
    if (index === null) return;
    thumbRefs.current[index]?.scrollIntoView({
      behavior: reduceMotion ? "auto" : "smooth",
      inline: "center",
      block: "nearest",
    });
  }, [index, reduceMotion]);

  /* Preload neighbours for instant switches. */
  useEffect(() => {
    if (index === null || photos.length < 2) return;
    [index - 1, index + 1].forEach((neighbour) => {
      const photo = photos[(neighbour + photos.length) % photos.length];
      if (photo) new Image().src = photo.photo;
    });
  }, [index, photos]);

  const onPointerDown = (event: ReactPointerEvent) => {
    pointerStartX.current = event.clientX;
  };

  const onPointerUp = (event: ReactPointerEvent) => {
    if (pointerStartX.current === null) return;
    const dx = event.clientX - pointerStartX.current;
    pointerStartX.current = null;
    if (Math.abs(dx) >= SWIPE_THRESHOLD_PX) {
      go(dx < 0 ? 1 : -1);
    }
  };

  const photo = open ? photos[index] : null;

  const slide = {
    enter: (dir: number) =>
      reduceMotion
        ? { opacity: 0 }
        : { opacity: 0, x: dir * 64, scale: 0.985 },
    center: reduceMotion
      ? { opacity: 1 }
      : { opacity: 1, x: 0, scale: 1 },
    exit: (dir: number) =>
      reduceMotion
        ? { opacity: 0 }
        : { opacity: 0, x: dir * -64, scale: 0.985 },
  };

  return (
    <AnimatePresence>
      {open && photo ? (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.22 }}
          className="darkroom fixed inset-0 z-[80] flex flex-col bg-black/90 backdrop-blur-md"
          role="dialog"
          aria-modal="true"
          aria-label={t("lightbox.label")}
          onClick={onClose}
        >
          {/* Top bar: counter + close */}
          <div
            className="flex items-center justify-between px-4 py-3 md:px-6"
            onClick={(event) => event.stopPropagation()}
          >
            <span className="glass rounded-pill px-3.5 py-1.5 text-xs font-medium tabular-nums text-text-muted">
              {t("lightbox.counter", {
                current: index + 1,
                total: photos.length,
              })}
            </span>
            <button
              type="button"
              onClick={onClose}
              aria-label={t("common.close")}
              className="glass grid size-10 place-items-center rounded-full text-text transition hover:scale-105 hover:border-primary"
            >
              <X size={18} aria-hidden="true" />
            </button>
          </div>

          {/* Stage */}
          <div
            className="relative flex min-h-0 flex-1 items-center justify-center px-2 md:px-20"
            onPointerDown={onPointerDown}
            onPointerUp={onPointerUp}
          >
            <AnimatePresence mode="popLayout" custom={direction} initial={false}>
              <motion.img
                key={photo.id ?? index}
                custom={direction}
                variants={slide}
                initial="enter"
                animate="center"
                exit="exit"
                transition={{ duration: 0.32, ease: EASE }}
                src={photo.photo}
                alt=""
                draggable={false}
                className="max-h-full max-w-full select-none rounded-card object-contain shadow-card"
                onClick={(event) => event.stopPropagation()}
              />
            </AnimatePresence>

            {photos.length > 1 ? (
              <>
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    go(-1);
                  }}
                  aria-label={t("lightbox.previous")}
                  className="glass absolute left-3 top-1/2 hidden size-11 -translate-y-1/2 place-items-center rounded-full text-text transition hover:scale-105 hover:border-primary md:grid"
                >
                  <ChevronLeft size={20} aria-hidden="true" />
                </button>
                <button
                  type="button"
                  onClick={(event) => {
                    event.stopPropagation();
                    go(1);
                  }}
                  aria-label={t("lightbox.next")}
                  className="glass absolute right-3 top-1/2 hidden size-11 -translate-y-1/2 place-items-center rounded-full text-text transition hover:scale-105 hover:border-primary md:grid"
                >
                  <ChevronRight size={20} aria-hidden="true" />
                </button>
              </>
            ) : null}
          </div>

          {/* Thumbnail filmstrip */}
          {photos.length > 1 ? (
            <div
              className="no-scrollbar flex gap-2 overflow-x-auto px-4 py-3 md:justify-center md:px-6"
              onClick={(event) => event.stopPropagation()}
            >
              {photos.map((thumb, thumbIndex) => (
                <button
                  key={thumb.id ?? thumbIndex}
                  ref={(el) => {
                    thumbRefs.current[thumbIndex] = el;
                  }}
                  type="button"
                  onClick={() => {
                    setDirection(thumbIndex > index ? 1 : -1);
                    onNavigate(thumbIndex);
                  }}
                  aria-label={t("lightbox.goTo", { number: thumbIndex + 1 })}
                  aria-current={thumbIndex === index}
                  className={`relative aspect-square w-14 shrink-0 overflow-hidden rounded-lg transition md:w-16 ${
                    thumbIndex === index
                      ? "ring-2 ring-[var(--color-primary)] shadow-glow"
                      : "opacity-45 hover:opacity-90"
                  }`}
                >
                  <img
                    src={thumb.photo}
                    alt=""
                    loading="lazy"
                    draggable={false}
                    className="h-full w-full object-cover"
                  />
                </button>
              ))}
            </div>
          ) : null}
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
