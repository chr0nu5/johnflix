import { useQuery } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import {
  EmptyState,
  ErrorState,
  Page,
} from "../components/PageStates";
import { PlaylistQuickAdd } from "../components/PlaylistQuickAdd";
import { WatchlistButton } from "../components/WatchlistButton";
import { apiClient } from "../lib/api";
import type {
  EpisodeSummary,
  MediaSummary,
  SeasonInfo,
} from "../lib/types";
import { normalizeList } from "../lib/utils";

export default function MediaDetail() {
  const { hash } = useParams<{ hash: string }>();
  const { t } = useTranslation();
  const [seasonNumber, setSeasonNumber] = useState<number | null>(null);

  const media = useQuery({
    queryKey: ["media", hash],
    queryFn: () => apiClient.get<MediaSummary>(`/media/${hash}/`),
    enabled: Boolean(hash),
  });

  const seasons = useQuery({
    queryKey: ["media-seasons", hash],
    queryFn: () => apiClient.get<unknown>(`/media/${hash}/seasons/`),
    enabled: Boolean(hash),
  });

  /* Legacy behavior: hidden seasons are filtered client-side too. */
  const visibleSeasons = normalizeList<SeasonInfo>(seasons.data).filter(
    (season) => !season.hidden,
  );

  useEffect(() => {
    if (seasonNumber === null && visibleSeasons.length > 0) {
      setSeasonNumber(visibleSeasons[0].number);
    }
  }, [seasonNumber, visibleSeasons]);

  const episodes = useQuery({
    queryKey: ["media-episodes", hash, seasonNumber],
    queryFn: () =>
      apiClient.get<unknown>(
        `/media/${hash}/seasons/${seasonNumber}/episodes/`,
      ),
    enabled: Boolean(hash) && seasonNumber !== null,
  });

  const episodeList = normalizeList<EpisodeSummary>(episodes.data);
  const title = media.data?.title || media.data?.name || "";

  if (media.isError) {
    return (
      <Page>
        <ErrorState onRetry={() => media.refetch()} />
      </Page>
    );
  }

  const backdrop = media.data?.backdrop || media.data?.cover;
  const resume = media.data?.continue_watching;

  return (
    <div className="w-full pb-28 md:pb-20">
      {/* Cinematic series hero: full-bleed backdrop + poster + big title. */}
      <header className="library-banner relative -mb-6 flex min-h-[56vh] items-end overflow-hidden md:min-h-[64vh]">
        {backdrop ? (
          <img
            src={backdrop}
            alt=""
            className="absolute inset-0 h-full w-full object-cover"
          />
        ) : null}
        <div
          className="absolute inset-0"
          aria-hidden="true"
          style={{
            background:
              "linear-gradient(to top, var(--color-bg) 8%, rgb(12 10 11 / 0.35) 52%, transparent 72%)," +
              "linear-gradient(96deg, rgb(12 10 11 / 0.9) 6%, transparent 58%)," +
              "linear-gradient(to bottom, rgb(12 10 11 / 0.55), transparent 20%)",
          }}
        />

        <div className="relative flex w-full items-end gap-8 px-[3vw] pb-12 pt-40">
          {media.data?.cover ? (
            <img
              src={media.data.cover}
              alt={title}
              className="tile hidden aspect-[2/3] w-44 shrink-0 object-cover lg:block xl:w-52"
            />
          ) : null}
          <div className="min-w-0">
            {media.isPending ? (
              <div className="space-y-3">
                <div className="skeleton h-12 w-96 max-w-full" />
                <div className="skeleton h-4 w-72 max-w-full" />
              </div>
            ) : (
              <>
                <h1
                  className="font-display font-bold leading-[1.05] tracking-[-0.02em]"
                  style={{
                    fontSize: "clamp(2.2rem, 4.5vw, 4rem)",
                    textShadow: "0 4px 40px rgb(0 0 0 / 0.55)",
                  }}
                >
                  {title}
                </h1>
                {media.data?.description ? (
                  <p className="mt-4 line-clamp-3 max-w-2xl text-base text-text-muted md:text-lg">
                    {media.data.description}
                  </p>
                ) : null}
                <div className="mt-7 flex flex-wrap items-center gap-3">
                  {resume ? (
                    <Link
                      to={`/player/${resume.episode_hash}`}
                      className="bg-aurora inline-flex h-11 items-center gap-2 rounded-pill px-6 text-sm font-semibold text-white shadow-glow transition hover:scale-[1.03]"
                    >
                      <Play size={17} fill="currentColor" aria-hidden="true" />
                      {t("mediaPage.continueWatching", {
                        season: resume.season_number,
                        episode: resume.episode_number,
                      })}
                    </Link>
                  ) : null}
                  {hash ? (
                    <WatchlistButton
                      hash={hash}
                      kind="media"
                      initial={media.data?.is_watchlist}
                      showLabel
                    />
                  ) : null}
                  {hash ? (
                    <PlaylistQuickAdd
                      itemHash={hash}
                      kind="media"
                      showLabel
                    />
                  ) : null}
                </div>
              </>
            )}
          </div>
        </div>
      </header>

      <div className="episodes relative z-10 w-full px-[3vw]">

      {visibleSeasons.length > 0 ? (
        <div className="no-scrollbar mb-8 flex gap-2.5 overflow-x-auto">
          {visibleSeasons.map((season) => (
            <button
              key={season.hash}
              type="button"
              onClick={() => setSeasonNumber(season.number)}
              className={`shrink-0 rounded-pill px-5 py-2 text-sm font-semibold transition ${
                seasonNumber === season.number
                  ? "bg-aurora text-white shadow-glow"
                  : "glass text-text-muted hover:text-text"
              }`}
            >
              {season.name || t("mediaPage.season", { number: season.number })}
            </button>
          ))}
        </div>
      ) : null}

      <h2 className="mb-5 font-display text-2xl font-bold tracking-tight">
        {t("mediaPage.episodes")}
      </h2>

      {episodes.isPending || seasons.isPending ? (
        <div
          className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4"
          aria-hidden="true"
        >
          {Array.from({ length: 8 }).map((_, index) => (
            <div key={index} className="skeleton aspect-video" />
          ))}
        </div>
      ) : episodes.isError ? (
        <ErrorState onRetry={() => episodes.refetch()} />
      ) : episodeList.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="grid gap-x-6 gap-y-8 sm:grid-cols-2 lg:grid-cols-3 2xl:grid-cols-4">
          {episodeList.map((episode) => {
            const pct =
              episode.duration && episode.current_time
                ? Math.min(
                    (episode.current_time / episode.duration) * 100,
                    100,
                  )
                : (episode.progress ?? 0);
            return (
              <article key={episode.hash} className="group relative">
                <Link
                  to={`/player/${episode.hash}`}
                  className="block outline-none"
                >
                  <div className="tile aspect-video w-full">
                    {episode.cover ? (
                      <img
                        src={episode.cover}
                        alt={episode.title}
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full w-full items-center justify-center bg-gradient-to-br from-surface to-bg-elevated font-display text-text-muted">
                        {episode.number != null ? `E${episode.number}` : ""}
                      </div>
                    )}
                    <div className="tile-sheen" aria-hidden="true" />
                    <div className="absolute inset-0 flex items-center justify-center opacity-0 transition group-hover:opacity-100">
                      <span className="glass rounded-pill p-3.5 shadow-glow">
                        <Play
                          size={22}
                          fill="currentColor"
                          aria-hidden="true"
                        />
                      </span>
                    </div>
                    {pct > 0 ? (
                      <div className="absolute inset-x-0 bottom-0 h-[5px] bg-black/60">
                        <div
                          className="h-full bg-aurora"
                          style={{ width: `${pct}%` }}
                        />
                      </div>
                    ) : null}
                  </div>
                  <p className="mt-3 truncate text-[15px] font-medium text-text/90 transition group-hover:text-text">
                    {episode.number != null ? `${episode.number}. ` : ""}
                    {episode.title}
                  </p>
                  {episode.duration ? (
                    <p className="mt-0.5 text-xs text-text-muted">
                      {Math.round(episode.duration / 60)} min
                    </p>
                  ) : null}
                </Link>
                <div className="absolute right-2.5 top-2.5 z-20 opacity-100 transition-opacity duration-200 md:opacity-0 md:focus-within:opacity-100 md:group-hover:opacity-100">
                  <WatchlistButton
                    hash={episode.hash}
                    kind="episode"
                    initial={episode.is_watchlist}
                  />
                </div>
              </article>
            );
          })}
        </div>
      )}
      </div>
    </div>
  );
}
