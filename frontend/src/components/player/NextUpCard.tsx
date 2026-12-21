import { Play } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useTranslation } from "react-i18next";

interface NextUpCardProps {
  label: string;
  title: string;
  sub?: string | null;
  cover?: string | null;
  /** Seconds remaining; null hides the countdown UI (prompt-only phase). */
  countdown: number | null;
  countdownTotal?: number;
  onCancel: () => void;
  onPlayNow: () => void;
}

/** Glass "next up" card with aurora countdown bar (episodes & playlists). */
export function NextUpCard({
  label,
  title,
  sub,
  cover,
  countdown,
  countdownTotal = 10,
  onCancel,
  onPlayNow,
}: NextUpCardProps) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();

  return (
    <motion.div
      initial={reduceMotion ? { opacity: 0 } : { opacity: 0, x: 64 }}
      animate={reduceMotion ? { opacity: 1 } : { opacity: 1, x: 0 }}
      exit={reduceMotion ? { opacity: 0 } : { opacity: 0, x: 64 }}
      transition={{ type: "spring", stiffness: 300, damping: 30 }}
      className="up-next glass pointer-events-auto absolute right-3 bottom-32 z-40 w-[min(92vw,360px)] rounded-2xl p-3 shadow-[var(--shadow-lift)] md:right-6"
    >
      <div className="flex gap-3">
        <button
          type="button"
          onClick={onPlayNow}
          aria-label={t("player.nextUp.playNow")}
          className="group relative aspect-video w-32 shrink-0 overflow-hidden rounded-xl bg-surface ring-1 ring-white/10"
        >
          {cover && (
            <img
              src={cover}
              alt=""
              className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
            />
          )}
          <span className="absolute inset-0 flex items-center justify-center bg-black/25 opacity-0 transition-opacity duration-200 group-hover:opacity-100">
            <Play size={22} fill="currentColor" className="text-white" aria-hidden="true" />
          </span>
        </button>
        <div className="min-w-0 flex-1">
          <p className="text-[10px] font-bold tracking-[0.2em] text-primary-hi uppercase">
            {label}
          </p>
          <h3 className="mt-0.5 line-clamp-2 text-sm font-semibold text-white">
            {title}
          </h3>
          {sub && <p className="mt-0.5 text-xs text-text-muted">{sub}</p>}
          {countdown !== null && countdown > 0 && (
            <p className="mt-1 text-xs font-medium text-text-muted tabular-nums">
              {t("player.nextUp.playingIn", { seconds: countdown })}
            </p>
          )}
        </div>
      </div>

      {countdown !== null && countdown > 0 && (
        <div className="mt-2.5 h-1 overflow-hidden rounded-full bg-white/15">
          <div
            className="bg-aurora h-full rounded-full transition-[width] duration-1000 ease-linear"
            style={{
              width: `${((countdownTotal - countdown) / countdownTotal) * 100}%`,
            }}
          />
        </div>
      )}

      <div className="mt-2.5 flex justify-end gap-2">
        <button
          type="button"
          onClick={onCancel}
          className="rounded-pill bg-white/10 px-3.5 py-1.5 text-xs font-semibold transition-colors hover:bg-white/20"
        >
          {t("player.nextUp.cancel")}
        </button>
        <button
          type="button"
          onClick={onPlayNow}
          className="bg-aurora rounded-pill px-3.5 py-1.5 text-xs font-semibold text-white transition-[filter] hover:brightness-110"
        >
          {t("player.nextUp.playNow")}
        </button>
      </div>
    </motion.div>
  );
}
