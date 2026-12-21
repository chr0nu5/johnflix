import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { KeyboardEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

const EASE = [0.22, 1, 0.36, 1] as const;

/**
 * Glass modal with a single name field — used to create and rename
 * playlists. Enter confirms, Escape/backdrop closes.
 */
export function NameDialog({
  open,
  title,
  initialValue = "",
  confirmLabel,
  pending = false,
  onConfirm,
  onClose,
}: {
  open: boolean;
  title: string;
  initialValue?: string;
  confirmLabel: string;
  pending?: boolean;
  onConfirm: (name: string) => void;
  onClose: () => void;
}) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();
  const [value, setValue] = useState(initialValue);

  useEffect(() => {
    if (open) setValue(initialValue);
  }, [open, initialValue]);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  const submit = () => {
    const name = value.trim();
    if (name && !pending) onConfirm(name);
  };

  const onInputKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Enter") {
      event.preventDefault();
      submit();
    }
  };

  return (
    <AnimatePresence>
      {open ? (
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={{ duration: 0.2 }}
          className="fixed inset-0 z-[70] grid place-items-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={onClose}
          role="dialog"
          aria-modal="true"
          aria-label={title}
        >
          <motion.div
            initial={reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.94, y: 14 }}
            animate={reduceMotion ? { opacity: 1 } : { opacity: 1, scale: 1, y: 0 }}
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.96, y: 8 }}
            transition={{ duration: 0.26, ease: EASE }}
            className="name-card glass w-full max-w-sm rounded-card border border-border bg-surface-glass p-6 shadow-card"
            onClick={(event) => event.stopPropagation()}
          >
            <h2 className="mb-4 font-display text-xl font-bold">{title}</h2>
            <input
              autoFocus
              value={value}
              onChange={(event) => setValue(event.target.value)}
              onKeyDown={onInputKeyDown}
              placeholder={t("playlists.namePlaceholder")}
              maxLength={255}
              className="mb-5 w-full rounded-xl border border-border bg-black/30 px-4 py-3 text-sm text-text outline-none transition focus:border-primary"
            />
            <div className="flex justify-end gap-2.5">
              <button
                type="button"
                onClick={onClose}
                className="glass rounded-pill px-5 py-2 text-sm font-medium text-text-muted transition hover:text-text"
              >
                {t("common.cancel")}
              </button>
              <button
                type="button"
                onClick={submit}
                disabled={!value.trim() || pending}
                className="rounded-pill bg-primary px-6 py-2 text-sm font-semibold text-white transition hover:bg-primary-hi disabled:opacity-50"
              >
                {pending ? t("common.loading") : confirmLabel}
              </button>
            </div>
          </motion.div>
        </motion.div>
      ) : null}
    </AnimatePresence>
  );
}
