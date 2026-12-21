import { Play } from "lucide-react";
import { motion, useReducedMotion } from "motion/react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import {
  episodeCode,
  PlayerContent,
  seasonNameOf,
} from "../../hooks/useMediaContent";
import { yearOf } from "./format";
import { OrbitView } from "./OrbitView";

interface PauseOverlayProps {
  content: PlayerContent;
  /** Resume playback — the Orbit's center star is clickable. */
  onResume: () => void;
}

const EASE = [0.22, 1, 0.36, 1] as const;

interface NavCardData {
  key: string;
  hash: string;
  cover?: string | null;
  topLabel?: string;
  title: string;
  sub?: string | null;
}

/**
 * Pause navigation. Movies (outside playlists) get the Orbit: current title
 * as the central star, related titles as satellites with their "why".
 * Episodes and playlist movies keep prev/next as large glass cards.
 */
export function PauseOverlay({ content, onResume }: PauseOverlayProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const reduceMotion = useReducedMotion();

  /* ---- Movie without playlist → the Orbit ---- */
  if (content.type === "movie" && !content.data.playlist) {
    return <OrbitView movie={content.data} onResume={onResume} />;
  }

  let heading: string | null = null;
  const cards: NavCardData[] = [];

  if (content.type === "episode") {
    const episode = content.data;
    const show = episode.media_info?.name || episode.media_info?.title;
    const season = seasonNameOf(episode);
    heading = [show, season].filter(Boolean).join(" — ") || null;

    if (episode.previous_episode) {
      const prev = episode.previous_episode;
      cards.push({
        key: "prev",
        hash: prev.hash,
        cover: prev.cover,
        topLabel: t("player.pausedOverlay.previous"),
        title: [
          episodeCode(prev.season_number ?? prev.season, prev.number),
          prev.title || prev.name,
        ]
          .filter(Boolean)
          .join(" — "),
      });
    }
    if (episode.next_episode) {
      const next = episode.next_episode;
      cards.push({
        key: "next",
        hash: next.hash,
        cover: next.cover,
        topLabel: t("player.pausedOverlay.next"),
        title: [
          episodeCode(next.season_number ?? next.season, next.number),
          next.title || next.name,
        ]
          .filter(Boolean)
          .join(" — "),
      });
    }
  } else {
    const movie = content.data;
    if (movie.playlist) {
      heading = t("player.pausedOverlay.playlist", {
        name: movie.playlist.name,
      });
      if (movie.previous_movie) {
        cards.push({
          key: "prev",
          hash: movie.previous_movie.hash,
          cover: movie.previous_movie.cover,
          topLabel: t("player.pausedOverlay.previous"),
          title: movie.previous_movie.title || movie.previous_movie.name || "",
          sub: yearOf(movie.previous_movie.date),
        });
      }
      if (movie.next_movie) {
        cards.push({
          key: "next",
          hash: movie.next_movie.hash,
          cover: movie.next_movie.cover,
          topLabel: t("player.pausedOverlay.next"),
          title: movie.next_movie.title || movie.next_movie.name || "",
          sub: yearOf(movie.next_movie.date),
        });
      }
    }
  }

  if (cards.length === 0) return null;

  return (
    <div className="screen-pause pointer-events-none absolute inset-x-0 bottom-36 z-10 flex flex-col items-center gap-4 px-4">
      {heading && (
        <motion.h2
          initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 14 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.4, ease: EASE }}
          className="sr-only"
        >
          {heading}
        </motion.h2>
      )}
      <div className="no-scrollbar pointer-events-auto flex max-w-full gap-5 overflow-x-auto px-2 pb-2">
        {cards.map((card, index) => (
          <motion.button
            key={card.key}
            type="button"
            onClick={() => navigate(`/player/${card.hash}`)}
            initial={reduceMotion ? { opacity: 0 } : { opacity: 0, y: 24 }}
            animate={{ opacity: 1, y: 0 }}
            whileHover={reduceMotion ? undefined : { scale: 1.05, y: -6 }}
            transition={{
              duration: 0.45,
              ease: EASE,
              delay: reduceMotion ? 0 : 0.08 * index,
            }}
            className="glass group w-60 shrink-0 rounded-2xl p-2.5 text-left transition-shadow duration-300 hover:border-primary/50 hover:shadow-[0_0_50px_rgb(var(--primary-rgb)/0.4)] md:w-72"
          >
            <span className="relative block aspect-video overflow-hidden rounded-xl bg-surface ring-1 ring-white/10 transition-all duration-300 group-hover:ring-primary/70">
              {card.cover && (
                <img
                  src={card.cover}
                  alt=""
                  loading="lazy"
                  className="h-full w-full object-cover transition-transform duration-500 group-hover:scale-105"
                />
              )}
              <span className="absolute inset-0 flex items-center justify-center bg-black/0 opacity-0 transition-opacity duration-300 group-hover:bg-black/35 group-hover:opacity-100">
                <Play
                  size={30}
                  fill="currentColor"
                  className="text-white drop-shadow-[0_0_14px_rgb(var(--primary-rgb)/0.9)]"
                  aria-hidden="true"
                />
              </span>
            </span>
            <span className="block px-1.5 pt-2.5 pb-1">
              {card.topLabel && (
                <span className="block text-[10px] font-bold tracking-[0.18em] text-primary-hi uppercase">
                  {card.topLabel}
                </span>
              )}
              <span className="mt-1 line-clamp-2 block text-sm font-semibold text-white transition-colors group-hover:text-primary-hi md:text-base">
                {card.title}
              </span>
              {card.sub && (
                <span className="block text-xs text-text-muted">{card.sub}</span>
              )}
            </span>
          </motion.button>
        ))}
      </div>
    </div>
  );
}
