import { useEffect, useState } from "react";

import { apiClient, ResourceNotFound } from "../lib/api";
import type {
  EpisodeDetail,
  GenreTag,
  MovieDetail,
  RelatedRef,
  UserProfile,
} from "../lib/types";

/*
 * Local widenings over the shared contract: fields the backend serializes
 * for the player that the shared types don't declare (kept local so lib/**
 * stays untouched).
 */

export interface EpisodeRef extends RelatedRef {
  season_number?: number;
  date?: string | null;
}

export interface MovieRef extends RelatedRef {
  date?: string | null;
}

export interface EpisodeMediaInfo {
  hash: string;
  name?: string;
  title?: string;
  cover?: string | null;
  backdrop?: string | null;
  genre?: GenreTag[];
}

export interface EpisodeDetailFull extends EpisodeDetail {
  media_info?: EpisodeMediaInfo | null;
  next_episode?: EpisodeRef | null;
  previous_episode?: EpisodeRef | null;
}

export interface MovieDetailFull extends MovieDetail {
  original_language?: string | null;
  tagline?: string | null;
  next_movie?: MovieRef | null;
  previous_movie?: MovieRef | null;
}

export type PlayerContent =
  | { type: "movie"; data: MovieDetailFull }
  | { type: "episode"; data: EpisodeDetailFull };

export function seasonNumberOf(episode: EpisodeDetailFull): number | undefined {
  if (typeof episode.season === "number") return episode.season;
  return episode.season?.number;
}

export function seasonNameOf(episode: EpisodeDetailFull): string | undefined {
  if (episode.season && typeof episode.season === "object") {
    return episode.season.name;
  }
  return undefined;
}

/** "S01E04" — null when either part is unknown. */
export function episodeCode(
  season?: number | null,
  number?: number | null,
): string | null {
  if (season == null || number == null) return null;
  return `S${String(season).padStart(2, "0")}E${String(number).padStart(2, "0")}`;
}

/** Legacy tab/page title: "Show - S01E02 - Episode" or "Movie title". */
export function playerTitle(content: PlayerContent): string {
  if (content.type === "movie") return content.data.title;
  const episode = content.data;
  const show = episode.media_info?.name || episode.media_info?.title;
  const code = episodeCode(seasonNumberOf(episode), episode.number);
  return [show, code, episode.title].filter(Boolean).join(" - ");
}

/**
 * Player content loader — legacy contract: try /episodes/:hash/ first and
 * fall back to /movies/:hash/. Also resolves the admin flag (offset tuner /
 * AI subtitles) and keeps document.title in sync while mounted.
 */
export function useMediaContent(
  hash: string | undefined,
  brandName: string,
  kind?: string,
) {
  const [content, setContent] = useState<PlayerContent | null>(null);
  const [failed, setFailed] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setContent(null);
    setFailed(false);

    if (!hash) {
      setFailed(true);
      return;
    }

    (async () => {
      if (kind !== "movie")
        try {
          const episode = await apiClient.get<EpisodeDetailFull>(
            `/episodes/${hash}/`,
          );
          if (!cancelled) setContent({ type: "episode", data: episode });
          return;
        } catch (error) {
          if (cancelled) return;
          if (!(error instanceof ResourceNotFound)) {
            setFailed(true);
            return;
          }
        }
      try {
        const movie = await apiClient.get<MovieDetailFull>(`/movies/${hash}/`);
        if (!cancelled) setContent({ type: "movie", data: movie });
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [hash, kind]);

  useEffect(() => {
    let cancelled = false;
    apiClient
      .get<UserProfile>("/profile/")
      .then((profile) => {
        if (!cancelled) setIsAdmin(!!profile.is_superuser);
      })
      .catch(() => {
        /* keep member behavior on failure */
      });
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (content) {
      document.title = `${playerTitle(content)} - ${brandName}`;
    }
    return () => {
      document.title = brandName;
    };
  }, [content, brandName]);

  return {
    content,
    movie: content?.type === "movie" ? content.data : null,
    episode: content?.type === "episode" ? content.data : null,
    failed,
    isAdmin,
  };
}
