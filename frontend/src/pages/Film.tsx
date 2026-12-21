import { Poster } from "../components/Poster";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, ArrowLeft, PencilLine, Play, Orbit } from "lucide-react";
import { Link, useParams } from "react-router";
import { Art, duration, Title, Trio, useCopy } from "../components/Lume";
import { ErrorState } from "../components/PageStates";
import { WatchlistButton } from "../components/WatchlistButton";
import { PlaylistQuickAdd } from "../components/PlaylistQuickAdd";
import { apiClient } from "../lib/api";
import { isSuperuser } from "../lib/hidden";
import type { HomeMovie } from "../lib/types";
import { yearOf } from "../lib/utils";

type Detail = HomeMovie & {
  original_language?: string;
  width?: number;
  height?: number;
  subtitle?: { label: string };
  audio_tracks?: { label: string }[];
  next_movie?: HomeMovie;
  previous_movie?: HomeMovie;
  keywords?: string;
};

export default function Film() {
  const { hash } = useParams();
  const copy = useCopy();
  const {
    data: film,
    isPending,
    refetch,
  } = useQuery({
    queryKey: ["film", hash],
    queryFn: () => apiClient.get<Detail>(`/movies/${hash}/`),
  });
  const { data } = useQuery({
    queryKey: ["similar", hash],
    queryFn: () =>
      apiClient.get<{ items: HomeMovie[] }>("/discovery/session/", {
        similar: hash,
      }),
  });
  if (isPending) return <div role="progressbar" className="jf-load" />;
  if (!film)
    return (
      <div className="jf-page">
        <ErrorState onRetry={refetch} />
      </div>
    );
  const time = film.progress?.time || 0;
  const resume = time > 0 && time < (film.duration || 0) * 0.95;
  return (
    <>
      <section className="film-sheet">
        <div className="film-print">
          <Art key={hash} item={film} eager />
          <Link to="/movies" className="film-back">
            <ArrowLeft size={17} />
            {copy("Filmes", "Movies")}
          </Link>
          <Link
            className="film-start"
            to={`/player/${hash}`}
            aria-label={copy("Reproduzir filme", "Play film")}
          >
            <Play fill="currentColor" size={25} />
          </Link>
          {resume && (
            <i style={{ width: `${(time / (film.duration || 1)) * 100}%` }} />
          )}
        </div>
        <div className="film-notes">
          {film.cover && (
            <div className="film-poster">
              <Poster key={hash} item={film} eager />
            </div>
          )}
          <div>
            <h1 className="film-title">
              <Title title={film.title} />
            </h1>
            <div className="jf-meta">
              {[
                yearOf(film.date),
                duration(film.duration),
                film.original_language?.toUpperCase(),
                film.height ? `${film.height}p` : "",
                film.tmdb_rating ? "★ " + film.tmdb_rating.toFixed(1) : "",
              ]
                .filter(Boolean)
                .map((v, i) => (
                  <span key={i}>{v}</span>
                ))}
            </div>

            <div className="jf-actions">
              <Link className="jf-play" to={`/player/${hash}`}>
                <Play size={17} fill="currentColor" />
                {resume
                  ? copy("Continuar", "Resume")
                  : copy("Assistir", "Play")}
              </Link>
              <WatchlistButton
                hash={film.hash}
                kind="movie"
                initial={film.is_watchlist}
                showLabel
              />
              <PlaylistQuickAdd itemHash={film.hash} kind="movie" />
              <Link className="jf-link" to={`/explore?hash=${film.hash}`}>
                <Orbit size={17} />
                {copy("Conexões", "Connections")}
              </Link>
              {isSuperuser() && (
                <Link className="jf-link" to={`/studio/${hash}`}>
                  <PencilLine size={16} />
                  {copy("Enriquecer", "Enrich")}
                </Link>
              )}
            </div>
            {film.tagline && <blockquote>{film.tagline}</blockquote>}
            <p>{film.description}</p>
          </div>
        </div>
      </section>
      <div className="jf-film-data">
        <div className="jf-controls">
          {film.genre?.map((g) => (
            <Link key={g.hash} to={`/search?genre=${g.hash}`}>
              {g.name}
            </Link>
          ))}
        </div>
        {!!film.tag?.length && (
          <div className="jf-people">
            {film.tag.map((t) => (
              <Link key={t.hash} to={`/search?tag=${t.hash}`}>
                {t.name}
              </Link>
            ))}
          </div>
        )}
        <p>
          {[
            film.subtitle?.label,
            ...(film.audio_tracks || []).map((a) => a.label),
          ]
            .filter(Boolean)
            .join(" · ")}
        </p>
        {[film.previous_movie, film.next_movie].map(
          (f) =>
            f && (
              <Link
                key={f.hash}
                className="jf-link mr-6 mt-5"
                to={`/filme/${f.hash}`}
              >
                {f.title}
                <ArrowRight size={16} />
              </Link>
            ),
        )}
        {!!data?.items.length && (
          <>
            <div className="jf-row mt-12">
              <h2>{copy("No mesmo clima", "More like this")}</h2>
            </div>
            <Trio items={data.items} />
          </>
        )}
      </div>
    </>
  );
}
