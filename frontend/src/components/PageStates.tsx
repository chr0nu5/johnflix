import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { ReactNode } from "react";
import { useTranslation } from "react-i18next";

export function Page({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`atlas w-full px-[3vw] pt-28 pb-28 md:pb-20 ${className}`}>
      {children}
    </div>
  );
}

export function PageHeading({
  title,
  subtitle,
}: {
  title: string;
  subtitle?: string;
}) {
  return (
    <header className="index-heading mb-10">
      <h1 className="font-display text-4xl font-bold tracking-tight md:text-6xl">
        {title}
      </h1>
      {subtitle ? (
        <p className="mt-3 text-lg text-text-muted">{subtitle}</p>
      ) : null}
    </header>
  );
}

/** Shimmering skeleton grid used while cover grids load. */
export function LoadingGrid({ count = 12 }: { count?: number }) {
  return (
    <div
      className="grid gap-4"
      style={{
        gridTemplateColumns: "repeat(auto-fill, minmax(176px, 1fr))",
      }}
      aria-hidden="true"
    >
      {Array.from({ length: count }).map((_, index) => (
        <div key={index}>
          <div className="skeleton aspect-[2/3] w-full" />
          <div className="skeleton mt-2 h-4 w-3/4" />
        </div>
      ))}
    </div>
  );
}

export function RailSkeleton() {
  return (
    <div className="mb-10" aria-hidden="true">
      <div className="skeleton mb-4 h-6 w-52" />
      <div className="flex gap-3 overflow-hidden">
        {Array.from({ length: 8 }).map((_, index) => (
          <div
            key={index}
            className="skeleton aspect-[2/3] w-[150px] shrink-0 md:w-[176px]"
          />
        ))}
      </div>
    </div>
  );
}

export function ErrorState({
  message,
  onRetry,
}: {
  message?: string;
  onRetry?: () => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="glass mx-auto my-16 flex max-w-md flex-col items-center gap-4 rounded-card p-8 text-center">
      <p className="font-display text-lg font-semibold">{t("common.error")}</p>
      {message ? <p className="text-sm text-text-muted">{message}</p> : null}
      {onRetry ? (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-pill bg-primary px-5 py-2 text-sm font-semibold text-bg transition hover:bg-primary-hi"
        >
          {t("common.retry")}
        </button>
      ) : null}
    </div>
  );
}

export function EmptyState({
  message,
  action,
}: {
  message?: string;
  action?: { to: string; label: string };
}) {
  const { t } = useTranslation();
  return (
    <div className="vacant glass mx-auto my-16 max-w-md rounded-card p-8 text-center text-text-muted">
      {message ?? t("common.empty")}
      {action && (
        <Link className="jf-play" to={action.to}>
          {action.label}
          <ArrowUpRight size={18} />
        </Link>
      )}
    </div>
  );
}
