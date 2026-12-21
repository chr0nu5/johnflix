import { ButtonHTMLAttributes, forwardRef, ReactNode } from "react";

interface CtrlButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** Accessible name — also used as the tooltip. */
  label: string;
  active?: boolean;
  children: ReactNode;
}

/** Round ghost icon button used across the control bar. */
export const CtrlButton = forwardRef<HTMLButtonElement, CtrlButtonProps>(
  function CtrlButton({ label, active, className = "", children, ...rest }, ref) {
    return (
      <button
        ref={ref}
        type="button"
        aria-label={label}
        title={label}
        className={`relative flex shrink-0 items-center justify-center rounded-full p-2 transition-all duration-200 hover:bg-white/10 disabled:pointer-events-none disabled:opacity-40 md:p-2.5 ${
          active
            ? "text-primary-hi drop-shadow-[0_0_10px_rgb(var(--primary-rgb)/0.85)]"
            : "text-white/85 hover:text-white"
        } ${className}`}
        {...rest}
      >
        {children}
      </button>
    );
  },
);
