import { Bookmark, BookmarkCheck } from "lucide-react";
import { MouseEvent } from "react";
import { useTranslation } from "react-i18next";

import { WatchlistKind, useWatchlistToggle } from "../lib/watchlist";

/**
 * Round glass bookmark toggle. Safe to render inside <Link> cards —
 * clicks never bubble into navigation.
 */
export function WatchlistButton({
  hash,
  kind,
  initial,
  size = 15,
  showLabel = false,
  className = "",
}: {
  hash: string;
  kind: WatchlistKind;
  initial?: boolean;
  size?: number;
  showLabel?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const { inWatchlist, pending, toggle } = useWatchlistToggle(
    hash,
    kind,
    initial,
  );

  const onClick = (event: MouseEvent) => {
    event.preventDefault();
    event.stopPropagation();
    if (!pending) toggle();
  };

  const label = inWatchlist
    ? t("watchlistBtn.remove")
    : t("watchlistBtn.add");

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      aria-pressed={inWatchlist}
      className={`glass ${showLabel ? "inline-flex h-11 items-center gap-2 rounded-pill px-5 text-sm font-semibold" : "grid size-9 place-items-center rounded-full"} transition hover:scale-[1.03] hover:border-primary ${
        inWatchlist ? "text-primary-hi shadow-glow" : "text-text"
      } ${className}`}
    >
      {inWatchlist ? (
        <BookmarkCheck size={size} aria-hidden="true" />
      ) : (
        <Bookmark size={size} aria-hidden="true" />
      )}
      {showLabel ? label : null}
    </button>
  );
}
