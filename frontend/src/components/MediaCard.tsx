import { useVote } from "../lib/experience";
import { useState } from "react";
import { Clip } from "./Clip";
import { duration, Title } from "./Lume";
import { catalogCopy } from "../lib/catalogCopy";
import { useTranslation } from "react-i18next";
import { Poster } from "./Poster";
import { Heart, Info, Play } from "lucide-react";
import { Link } from "react-router";

import type { HomeMovie } from "../lib/types";
import { playTarget, progressPercent, yearOf } from "../lib/utils";
import { PlaylistQuickAdd } from "./PlaylistQuickAdd";
import { Tilt } from "./Tilt";
import { WatchlistButton } from "./WatchlistButton";

/** Content-library cards are containers; movies, episodes and series are actionable. */
function cardKind(item: HomeMovie): "movie" | "episode" | "media" | null {
  if (item.type === "content") return null;
  if (item.type === "media") return "media";
  if (item.preview_episode?.hash || item.first_episode_hash) return null;
  return item.type === "episode" ? "episode" : "movie";
}

/**
 * variant="wide" (general listings): 16:9 card on the TMDB backdrop,
 * falling back to the cover — which for non-TMDB titles IS a frame
 * extracted from the video by the pipeline.
 * variant="poster": classic 2:3, used by the home poster shelves.
 */
export function MediaCard({
  item,
  to,
  className = "",
  variant = "poster",
  actions = true,
  favorite = false,
}: {
  item: HomeMovie;
  to?: string;
  className?: string;
  variant?: "poster" | "wide";
  /** Hover quick-actions (watchlist / add-to-playlist). */
  actions?: boolean;
  favorite?: boolean;
}) {
  const { i18n } = useTranslation();
  const [preview, setPreview] = useState(false);
  const pct = progressPercent(item);
  const title = item.title || item.name || "";
  const badge = item.deck_reason || item.reason;
  const year = yearOf(item.date);
  const wide = variant === "wide";
  const art = wide ? item.backdrop || item.cover : item.cover;
  const kind = actions ? cardKind(item) : null;

  return (
    <article
      onPointerEnter={(e) => {
        if (e.pointerType === "mouse") setPreview(true);
      }}
      onPointerLeave={() => setPreview(false)}
      onFocus={() => setPreview(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setPreview(false);
      }}
      className={`movie-tile group relative block ${className}`}
    >
      <Link to={to ?? playTarget(item)} className="block outline-none">
        <Tilt max={wide ? 6 : 8} className="relative">
          <div
            className={`tile w-full ${wide ? "aspect-video" : "aspect-[2/3]"}`}
          >
            {!wide ? (
              <Poster key={item.hash} item={item} />
            ) : art ? (
              <img
                src={art}
                alt=""
                loading="lazy"
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-surface to-bg-elevated p-4 text-center font-display text-base text-text-muted">
                {title}
              </div>
            )}

            {preview && (
              <Clip key={`clip-${item.hash}`} item={item} delay={900} quiet />
            )}
            {wide && (
              <span className="still-title" aria-hidden="true">
                <strong>
                  <Title title={title} />
                </strong>
                {(item.tagline || item.description) && (
                  <small>{item.tagline || item.description}</small>
                )}
              </span>
            )}
            <div className="tile-sheen" aria-hidden="true" />
            {kind && kind !== "media" && (
              <span className="tile-play" aria-hidden="true">
                <Play size={16} fill="currentColor" />
              </span>
            )}

            {badge ? (
              <span className="reason glass absolute left-2.5 top-2.5 max-w-[88%] truncate rounded-pill px-2.5 py-1 text-[11px] font-medium text-text">
                {catalogCopy(badge, i18n.language)}
              </span>
            ) : null}

            {pct > 0 ? (
              <div className="absolute inset-x-0 bottom-0 h-[5px] bg-black/60">
                <div
                  className="h-full bg-aurora"
                  style={{ width: `${pct}%` }}
                />
              </div>
            ) : null}
          </div>
        </Tilt>

        <div className="caption mt-3 px-0.5">
          <p className="truncate text-[15px] font-medium text-text/90 transition group-hover:text-text">
            {title}
          </p>
          <p className="mt-0.5 flex items-center gap-1.5 text-xs text-text-muted">
            {item.series || item.library ? (
              <span className="truncate">
                {item.series || catalogCopy(item.library || "", i18n.language)}
              </span>
            ) : null}
            {year ? <span>{year}</span> : null}
            {wide && item.duration ? (
              <span>· {duration(item.duration)}</span>
            ) : null}
            {wide && item.genre?.[0] ? (
              <span className="truncate">
                · {catalogCopy(item.genre[0].name, i18n.language)}
              </span>
            ) : null}
            {year &&
            typeof item.tmdb_rating === "number" &&
            item.tmdb_rating > 0 ? (
              <span aria-hidden="true">·</span>
            ) : null}
            {typeof item.tmdb_rating === "number" && item.tmdb_rating > 0 ? (
              <span className="inline-flex items-center gap-0.5">
                <span className="text-primary-hi">★</span>
                {item.tmdb_rating.toFixed(1)}
              </span>
            ) : null}
          </p>
        </div>
      </Link>

      {kind ? (
        <div className="tile-buttons absolute right-2.5 top-2.5 z-20 flex flex-col gap-2 opacity-100 transition-opacity duration-200 md:opacity-0 md:focus-within:opacity-100 md:group-hover:opacity-100">
          {favorite && <RemoveFavorite hash={item.hash} />}
          {kind !== "episode" && (
            <Link
              className="glass grid size-9 place-items-center rounded-full hover:text-primary"
              to={
                kind === "media" ? `/media/${item.hash}` : `/filme/${item.hash}`
              }
              aria-label={`Info · ${item.title}`}
            >
              <Info size={16} />
            </Link>
          )}
          <WatchlistButton
            hash={item.hash}
            kind={kind}
            initial={item.is_watchlist}
          />
          {kind === "movie" || kind === "media" ? (
            <PlaylistQuickAdd itemHash={item.hash} kind={kind} />
          ) : null}
        </div>
      ) : null}
    </article>
  );
}

function RemoveFavorite({ hash }: { hash: string }) {
  const update = useVote(hash);
  const { i18n } = useTranslation();
  const name = i18n.language.startsWith("pt")
    ? "Remover dos favoritos"
    : "Remove from favorites";
  return (
    <button
      className="glass grid size-9 place-items-center rounded-full text-primary"
      aria-label={name}
      title={name}
      disabled={update.isPending}
      onClick={() => update.mutate({ favorite: false })}
    >
      <Heart size={16} fill="currentColor" />
    </button>
  );
}

/** Responsive auto-fill grid — general listings use wide backdrop cards. */
export function CoverGrid({
  items,
  variant = "wide",
  favorites = false,
}: {
  items: HomeMovie[];
  favorites?: boolean;
  variant?: "poster" | "wide";
}) {
  return (
    <div
      className={`shelf-grid ${variant} grid gap-x-6 gap-y-9`}
      style={{
        gridTemplateColumns: `repeat(auto-fill, minmax(min(100%, ${
          variant === "wide" ? "300px" : "176px"
        }), 1fr))`,
      }}
    >
      {items.map((item) => (
        <MediaCard
          key={item.hash}
          item={item}
          variant={variant}
          favorite={favorites}
        />
      ))}
    </div>
  );
}
