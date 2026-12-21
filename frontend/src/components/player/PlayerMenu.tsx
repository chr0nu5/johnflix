import { Check } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { ReactNode, useEffect, useRef, useState } from "react";

import { CtrlButton } from "./CtrlButton";

export interface PlayerMenuItem {
  key: string;
  label: string;
  active?: boolean;
  hint?: string;
}

interface PlayerMenuProps {
  label: string;
  icon: ReactNode;
  items: PlayerMenuItem[];
  onSelect: (key: string) => void;
  /** Pin the control bar while open. */
  onOpenChange?: (open: boolean) => void;
  buttonActive?: boolean;
  heading?: string;
}

/** Glass popup menu anchored above a control-bar button. */
export function PlayerMenu({
  label,
  icon,
  items,
  onSelect,
  onOpenChange,
  buttonActive,
  heading,
}: PlayerMenuProps) {
  const [open, setOpen] = useState(false);
  const openRef = useRef(false);
  const rootRef = useRef<HTMLDivElement>(null);
  const reduceMotion = useReducedMotion();

  const onOpenChangeRef = useRef(onOpenChange);
  onOpenChangeRef.current = onOpenChange;

  const setOpenState = (next: boolean) => {
    if (openRef.current === next) return;
    openRef.current = next;
    setOpen(next);
    onOpenChangeRef.current?.(next);
  };

  useEffect(() => {
    if (!open) return;
    const onDocPointerDown = (event: PointerEvent) => {
      if (
        rootRef.current &&
        !rootRef.current.contains(event.target as Node)
      ) {
        openRef.current = false;
        setOpen(false);
        onOpenChangeRef.current?.(false);
      }
    };
    document.addEventListener("pointerdown", onDocPointerDown);
    return () => document.removeEventListener("pointerdown", onDocPointerDown);
  }, [open]);

  /* Unpin if unmounted while open (content switch, feature toggles off). */
  useEffect(
    () => () => {
      if (openRef.current) onOpenChangeRef.current?.(false);
    },
    [],
  );

  return (
    <div ref={rootRef} className="relative">
      <CtrlButton
        label={label}
        active={buttonActive || open}
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpenState(!openRef.current)}
      >
        {icon}
      </CtrlButton>
      <AnimatePresence>
        {open && (
          <motion.div
            role="menu"
            aria-label={label}
            initial={
              reduceMotion ? { opacity: 0 } : { opacity: 0, y: 10, scale: 0.95 }
            }
            animate={
              reduceMotion ? { opacity: 1 } : { opacity: 1, y: 0, scale: 1 }
            }
            exit={
              reduceMotion ? { opacity: 0 } : { opacity: 0, y: 6, scale: 0.97 }
            }
            transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
            className="screen-menu glass absolute right-0 bottom-full z-50 mb-3 min-w-44 rounded-2xl p-1.5 shadow-[var(--shadow-card)]"
          >
            {heading && (
              <p className="px-3 pt-2 pb-1 text-[10px] font-semibold tracking-[0.16em] text-text-muted uppercase">
                {heading}
              </p>
            )}
            <div className="no-scrollbar max-h-64 overflow-y-auto">
              {items.map((item) => (
                <button
                  key={item.key}
                  type="button"
                  role="menuitemradio"
                  aria-checked={!!item.active}
                  onClick={() => {
                    onSelect(item.key);
                    setOpenState(false);
                  }}
                  className={`flex w-full items-center justify-between gap-4 rounded-lg px-3 py-2 text-left text-sm whitespace-nowrap transition-colors hover:bg-white/10 ${
                    item.active ? "text-primary-hi" : "text-text"
                  }`}
                >
                  <span className="truncate">
                    {item.label}
                    {item.hint && (
                      <span className="ml-2 text-xs text-text-muted">
                        {item.hint}
                      </span>
                    )}
                  </span>
                  {item.active && <Check size={14} aria-hidden="true" />}
                </button>
              ))}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
