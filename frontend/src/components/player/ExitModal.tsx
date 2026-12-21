import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useTranslation } from "react-i18next";

interface ExitModalProps {
  open: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/** Glass exit confirmation — Enter confirms (→ home), Esc cancels. */
export function ExitModal({ open, onConfirm, onCancel }: ExitModalProps) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          key="exit-modal"
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="absolute inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={onCancel}
        >
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label={t("player.exit.title")}
            initial={
              reduceMotion ? { opacity: 0 } : { opacity: 0, y: 14, scale: 0.94 }
            }
            animate={
              reduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }
            }
            exit={
              reduceMotion ? { opacity: 0 } : { opacity: 0, y: 10, scale: 0.96 }
            }
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className="name-card glass w-full max-w-md rounded-3xl p-8 text-center shadow-[var(--shadow-lift)]"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 className="font-display text-2xl font-bold tracking-tight">
              {t("player.exit.title")}
            </h2>
            <p className="mt-2 text-sm text-text-muted">
              {t("player.exit.subtitle")}
            </p>
            <div className="mt-7 flex justify-center gap-3">
              {/* No autofocus: a focused button would hijack Space (play/pause). */}
              <button
                type="button"
                onClick={onConfirm}
                className="bg-aurora shadow-glow rounded-pill px-6 py-2.5 text-sm font-semibold text-white transition-[filter] hover:brightness-110"
              >
                {t("player.exit.confirm")}
              </button>
              <button
                type="button"
                onClick={onCancel}
                className="rounded-pill bg-white/10 px-6 py-2.5 text-sm font-semibold transition-colors hover:bg-white/20"
              >
                {t("player.exit.cancel")}
              </button>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
