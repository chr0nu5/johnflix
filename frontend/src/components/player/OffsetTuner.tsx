import { Timer, X } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useTranslation } from "react-i18next";

interface OffsetTunerProps {
  offset: number;
  onAdjust: (delta: number) => void;
  onReset: () => void;
  onClose: () => void;
}

const STEPS: Array<number> = [-2, -0.5, -0.1, 0.1, 0.5, 1];

function stepLabel(step: number): string {
  return `${step > 0 ? "+" : ""}${step}s`;
}

/** Admin subtitle sync tuner — persists via POST /subtitles/adjust-offset/. */
export function OffsetTuner({
  offset,
  onAdjust,
  onReset,
  onClose,
}: OffsetTunerProps) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();

  return (
    <motion.div
      initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 16, scale: 0.97 }}
      animate={reduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }}
      exit={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 12, scale: 0.97 }}
      transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
      className="glass pointer-events-auto absolute right-3 bottom-36 z-40 w-72 rounded-2xl p-4 shadow-[var(--shadow-lift)] md:right-6"
      role="group"
      aria-label={t("player.sync.title")}
    >
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Timer size={15} className="text-primary-hi" aria-hidden="true" />
          <span className="text-sm font-semibold">{t("player.sync.title")}</span>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label={t("player.sync.close")}
          className="rounded-full p-1 text-text-muted transition-colors hover:bg-white/10 hover:text-white"
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>

      <p className="mt-2 text-center font-display text-xl font-bold tabular-nums text-primary-hi">
        {offset >= 0 ? "+" : ""}
        {offset.toFixed(2)}s
      </p>

      <div className="mt-3 grid grid-cols-4 gap-1.5">
        {STEPS.slice(0, 3).map((step) => (
          <button
            key={step}
            type="button"
            onClick={() => onAdjust(step)}
            className="rounded-lg bg-white/8 py-1.5 text-xs font-semibold tabular-nums transition-colors hover:bg-white/15"
          >
            {stepLabel(step)}
          </button>
        ))}
        <button
          type="button"
          onClick={onReset}
          className="bg-aurora rounded-lg py-1.5 text-xs font-semibold text-white transition-[filter] hover:brightness-110"
        >
          {t("player.sync.reset")}
        </button>
        {STEPS.slice(3).map((step) => (
          <button
            key={step}
            type="button"
            onClick={() => onAdjust(step)}
            className="rounded-lg bg-white/8 py-1.5 text-xs font-semibold tabular-nums transition-colors hover:bg-white/15"
          >
            {stepLabel(step)}
          </button>
        ))}
      </div>
    </motion.div>
  );
}
