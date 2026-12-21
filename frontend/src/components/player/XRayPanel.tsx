import { Bookmark, BookmarkCheck, Sparkles, Star } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import {
  episodeCode,
  PlayerContent,
  seasonNameOf,
  seasonNumberOf,
} from "../../hooks/useMediaContent";
import { useOrbitRecommendations } from "../../hooks/useOrbitRecommendations";
import { useSiteConfig } from "../../lib/config";
import type { GenreTag } from "../../lib/types";
import { useWatchlistToggle } from "../../lib/watchlist";
import { AddToPlaylist } from "./AddToPlaylist";
import { assetUrl, formatMillions } from "./format";
import { orbitReasonLabel } from "./OrbitView";

interface XRayPanelProps {
  content: PlayerContent;
}

const EASE = [0.22, 1, 0.36, 1] as const;

/** X-Ray watchlist toggle — full-width glass row matching AddToPlaylist. */
function WatchlistRow({
  hash,
  kind,
  initial,
}: {
  hash: string;
  kind: "movie" | "episode";
  initial?: boolean;
}) {
  const { t } = useTranslation();
  const { inWatchlist, pending, toggle } = useWatchlistToggle(
    hash,
    kind,
    initial,
  );

  return (
    <button
      type="button"
      onClick={() => {
        if (!pending) toggle();
      }}
      aria-pressed={inWatchlist}
      className={`glass flex w-full items-center gap-2.5 rounded-2xl px-4 py-3.5 text-left text-sm font-semibold transition-colors hover:bg-white/10 ${
        inWatchlist ? "text-primary-hi" : ""
      }`}
    >
      {inWatchlist ? (
        <BookmarkCheck size={17} className="text-primary-hi" aria-hidden="true" />
      ) : (
        <Bookmark size={17} className="text-primary-hi" aria-hidden="true" />
      )}
      {inWatchlist ? t("watchlistBtn.remove") : t("watchlistBtn.add")}
    </button>
  );
}

/**
 * Pause X-Ray: side panel with metadata, genre chips (→ /search?genre=) and
 * cast with aurora-ring avatars (→ /search?tag=). Topped by a "connected to"
 * chip carrying the reason of the most similar orbit pick.
 */
export function XRayPanel({ content }: XRayPanelProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { config } = useSiteConfig();
  const reduceMotion = useReducedMotion();

  /* Shared query key with OrbitView — a single request feeds both. */
  const { data: orbitItems } = useOrbitRecommendations(
    content.type === "movie" && !content.data.playlist
      ? content.data.hash
      : undefined,
  );
  const closest = orbitItems?.[0];

  const container = {
    hidden: {},
    show: { transition: { staggerChildren: reduceMotion ? 0 : 0.07 } },
  };
  const item = {
    hidden: reduceMotion ? { opacity: 0 } : { opacity: 0, x: -28 },
    show: reduceMotion
      ? { opacity: 1 }
      : { opacity: 1, x: 0, transition: { duration: 0.45, ease: EASE } },
  };

  const infoRows: Array<{ label: string; value: ReactNode }> = [];
  let genres: GenreTag[] = [];
  let cast: GenreTag[] = [];

  if (content.type === "movie") {
    const movie = content.data;
    if (movie.tmdb_rating) {
      infoRows.push({
        label: t("player.xray.rating"),
        value: (
          <span className="flex items-center gap-1">
            <Star
              size={13}
              className="fill-amber-400 text-amber-400"
              aria-hidden="true"
            />
            {movie.tmdb_rating.toFixed(1)}
            {movie.tmdb_votes ? (
              <span className="font-normal text-text-muted">
                {t("player.xray.votes", {
                  votes: (movie.tmdb_votes / 1000).toFixed(1),
                })}
              </span>
            ) : null}
          </span>
        ),
      });
    }
    if (movie.original_language) {
      infoRows.push({
        label: t("player.xray.language"),
        value: movie.original_language.toUpperCase(),
      });
    }
    const budget = formatMillions(movie.budget);
    if (budget) {
      infoRows.push({ label: t("player.xray.budget"), value: budget });
    }
    const revenue = formatMillions(movie.revenue);
    if (revenue) {
      infoRows.push({ label: t("player.xray.revenue"), value: revenue });
    }
    genres = (movie.genre || []).slice(0, 4);
    cast = (movie.tag || []).slice(0, 4);
  } else {
    const episode = content.data;
    infoRows.push({
      label: t("player.xray.show"),
      value: episode.media_info?.name || episode.media_info?.title || "—",
    });
    const code = episodeCode(seasonNumberOf(episode), episode.number);
    if (code) {
      infoRows.push({ label: t("player.xray.episode"), value: code });
    }
    const season = seasonNameOf(episode);
    if (season) {
      infoRows.push({ label: t("player.xray.season"), value: season });
    }
    genres = (episode.media_info?.genre || []).slice(0, 4);
  }

  /* "Connected to <closest pick> — same vibe" (reason inline, lowered). */
  const closestReason = closest ? orbitReasonLabel(t, closest) : null;
  const closestReasonInline = closestReason
    ? closestReason.charAt(0).toLocaleLowerCase() + closestReason.slice(1)
    : null;

  return (
    <motion.aside
      variants={container}
      initial="hidden"
      animate="show"
      className="screen-facts no-scrollbar pointer-events-auto absolute top-24 bottom-40 left-0 z-10 hidden w-[320px] flex-col gap-4 overflow-y-auto px-5 md:flex"
      aria-label="X-Ray"
    >
      {closest && (
        <motion.section variants={item}>
          <button
            type="button"
            onClick={() => navigate(`/player/${closest.hash}`)}
            className="glass group flex w-full items-center gap-2.5 rounded-2xl border-primary/25 px-4 py-3 text-left transition-all duration-300 hover:border-primary/60 hover:shadow-[0_0_30px_rgb(var(--primary-rgb)/0.35)]"
          >
            <Sparkles
              size={15}
              className="shrink-0 text-primary-hi"
              aria-hidden="true"
            />
            <span className="min-w-0 text-xs leading-relaxed text-white/90">
              <span className="font-semibold transition-colors group-hover:text-primary-hi">
                {t("player.xray.connected", { title: closest.title })}
              </span>
              <span className="text-text-muted"> — {closestReasonInline}</span>
            </span>
          </button>
        </motion.section>
      )}

      <motion.section variants={item}>
        <WatchlistRow
          hash={content.data.hash}
          kind={content.type}
          initial={content.data.is_watchlist}
        />
      </motion.section>

      {content.type === "movie" && (
        <motion.section variants={item}>
          <AddToPlaylist movieHash={content.data.hash} />
        </motion.section>
      )}

      {infoRows.length > 0 && (
        <motion.section variants={item} className="glass rounded-2xl p-4">
          <h3 className="text-[11px] font-bold tracking-[0.18em] text-text-muted uppercase">
            {content.type === "movie"
              ? t("player.xray.movieInfo")
              : t("player.xray.episodeInfo")}
          </h3>
          <div className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3">
            {infoRows.map((row) => (
              <div key={row.label} className="min-w-0">
                <p className="text-[10px] font-semibold tracking-[0.14em] text-text-muted uppercase">
                  {row.label}
                </p>
                <p className="mt-0.5 truncate text-sm font-semibold text-white">
                  {row.value}
                </p>
              </div>
            ))}
          </div>
        </motion.section>
      )}

      {genres.length > 0 && (
        <motion.section variants={item} className="glass rounded-2xl p-4">
          <h3 className="text-[11px] font-bold tracking-[0.18em] text-text-muted uppercase">
            {t("player.xray.genres")}
          </h3>
          <div className="mt-3 flex flex-wrap gap-2">
            {genres.map((genre) => (
              <button
                key={genre.hash}
                type="button"
                onClick={() => navigate(`/search?genre=${genre.hash}`)}
                className="rounded-pill border border-white/10 bg-white/5 px-3.5 py-1.5 text-xs font-semibold text-white/85 transition-all duration-300 hover:border-primary/60 hover:bg-primary/10 hover:text-primary-hi hover:shadow-[0_0_22px_rgb(var(--primary-rgb)/0.4)]"
              >
                {genre.name}
              </button>
            ))}
          </div>
        </motion.section>
      )}

      {content.type === "movie" && cast.length > 0 && (
        <motion.section variants={item} className="glass rounded-2xl p-4">
          <h3 className="text-[11px] font-bold tracking-[0.18em] text-text-muted uppercase">
            {t("player.xray.cast")}
          </h3>
          <div className="mt-3 flex flex-col gap-1">
            {cast.map((person) => {
              const avatar = assetUrl(config.cdn_base, person.cover);
              return (
                <button
                  key={person.hash}
                  type="button"
                  onClick={() => navigate(`/search?tag=${person.hash}`)}
                  className="group flex items-center gap-3 rounded-xl p-1.5 text-left transition-colors hover:bg-white/10"
                >
                  <span className="relative h-11 w-11 shrink-0">
                    {/* Aurora ring, revealed on hover */}
                    <span
                      className="bg-aurora absolute -inset-[2.5px] rounded-full opacity-0 transition-opacity duration-300 group-hover:opacity-100"
                      aria-hidden="true"
                    />
                    <span
                      className="absolute inset-0 rounded-full bg-surface bg-cover bg-center ring-1 ring-white/10 transition-shadow duration-300 group-hover:shadow-[0_0_20px_rgb(var(--primary-rgb)/0.45)]"
                      style={
                        avatar
                          ? { backgroundImage: `url(${avatar})` }
                          : undefined
                      }
                      aria-hidden="true"
                    />
                  </span>
                  <span className="truncate text-sm font-medium transition-colors group-hover:text-primary-hi">
                    {person.name}
                  </span>
                </button>
              );
            })}
          </div>
        </motion.section>
      )}
    </motion.aside>
  );
}
