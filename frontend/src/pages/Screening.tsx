import { lazy, useEffect, useState } from "react";

import { Link, useLocation, useNavigate, useParams } from "react-router";
import {
  ArrowUpRight,
  Heart,
  Orbit,
  Play,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";

import { useScreening, useVote } from "../lib/experience";
import { yearOf } from "../lib/utils";
import {
  Art,
  duration,
  Title,
  useCopy,
  useCatalogLabel,
} from "../components/Lume";
import { Clip } from "../components/Clip";
import { PlaylistQuickAdd } from "../components/PlaylistQuickAdd";
import { WatchlistButton } from "../components/WatchlistButton";
import { ErrorState } from "../components/PageStates";
import { formatTime } from "../components/player/format";

import { Journal } from "../components/Journal";
const Player = lazy(() => import("./Player"));

export default function Screening() {
  const { hash = "" } = useParams();
  const { state } = useLocation();
  return (
    <Entry key={hash} hash={hash} continuing={state?.continuing === true} />
  );
}

function Entry({ hash, continuing }: { hash: string; continuing: boolean }) {
  const [playing, start] = useState(continuing);
  if (playing) return <Player />;
  return <Preview hash={hash} start={() => start(true)} />;
}

function Preview({ hash, start }: { hash: string; start: () => void }) {
  const copy = useCopy();
  const label = useCatalogLabel();
  const navigate = useNavigate();

  const { data: item, isPending, refetch } = useScreening(hash);
  const update = useVote(hash);
  const close = () =>
    window.history.state?.idx > 0
      ? navigate(-1)
      : navigate("/", { replace: true });
  useEffect(() => {
    const keyboard = (e: KeyboardEvent) => {
      if (
        e.key === "Escape" &&
        !e.defaultPrevented &&
        !document.querySelector('[role="menu"]')
      )
        close();
    };
    window.addEventListener("keydown", keyboard);
    return () => window.removeEventListener("keydown", keyboard);
  });
  const episode = item?.type === "episode";
  const resume = item?.progress?.time || 0;
  const actions = [
    {
      Icon: Heart,
      name: copy("Favorito", "Favorite"),
      pressed: !!item?.favorite,
      change: { favorite: !item?.favorite },
    },
    {
      Icon: ThumbsUp,
      name: copy("Gostei", "Like"),
      pressed: item?.rating === 1,
      change: { rating: item?.rating === 1 ? 0 : 1 },
    },
    {
      Icon: ThumbsDown,
      name: copy("Não gostei", "Dislike"),
      pressed: item?.rating === -1,
      change: { rating: item?.rating === -1 ? 0 : -1 },
    },
  ];
  return (
    <main
      className="screening"
      onClick={(e) => {
        if (e.target === e.currentTarget) close();
      }}
    >
      {item && <Art item={item} />}
      <section
        className="screening-panel"
        aria-label={copy("Antes da sessão", "Before the screening")}
      >
        <button
          className="jf-round ticket-close"
          aria-label={copy("Voltar", "Back")}
          onClick={close}
        >
          <X size={20} />
        </button>
        {isPending ? (
          <div role="progressbar" className="skeleton h-[65svh]" />
        ) : !item ? (
          <div className="p-16">
            <ErrorState onRetry={() => refetch()} />
            <button className="jf-play" onClick={start}>
              {copy("Abrir player", "Open player")}
            </button>
          </div>
        ) : (
          <>
            <div className="ticket-frame">
              <Art item={item} eager />
              <Clip item={item} delay={1200} />
              <div className="ticket-title">
                <span className="folio">
                  {episode
                    ? `${item.series}  /  ${copy("T", "S")}${item.season} · E${item.number}`
                    : copy("Sessão de cinema", "Film screening")}
                </span>
                <h1 className={item.title.length > 32 ? "compact" : ""}>
                  <Title title={item.title} />
                </h1>
              </div>
            </div>
            <div className="ticket-bottom">
              <div className="jf-meta">
                {[
                  yearOf(item.date),
                  duration(item.duration),
                  item.tmdb_rating ? `★ ${item.tmdb_rating.toFixed(1)}` : null,
                  ...(item.genre ?? []).map((g) => label(g.name)),
                  item.height ? `${item.height}p` : null,
                  item.has_subtitle ? copy("Legendado", "Subtitled") : null,
                ]
                  .filter(Boolean)
                  .map((v, i) => (
                    <span key={i}>{v}</span>
                  ))}
              </div>
              <div className="ticket-tools">
                <button autoFocus className="jf-play" onClick={start}>
                  <Play size={17} fill="currentColor" />
                  {resume > 0 && resume <= (item.duration || 0) * 0.95
                    ? `${copy("Continuar", "Resume")} · ${formatTime(resume)}`
                    : copy("Assistir", "Play")}
                </button>
                <WatchlistButton
                  hash={hash}
                  kind={item.type}
                  initial={item.is_watchlist}
                  size={18}
                />
                <PlaylistQuickAdd
                  itemHash={item.series_hash || hash}
                  kind={episode ? "media" : "movie"}
                />
                <div className="ticket-votes">
                  {actions.map(({ Icon, name, pressed, change }) => (
                    <button
                      className="jf-round"
                      key={name}
                      aria-pressed={pressed}
                      aria-label={name}
                      title={name}
                      disabled={update.isPending}
                      onClick={() => update.mutate(change)}
                    >
                      <Icon
                        size={18}
                        fill={pressed ? "currentColor" : "none"}
                      />
                    </button>
                  ))}
                </div>
              </div>
              <Journal hash={hash} resume={resume} />
              {update.isError && (
                <p role="alert">
                  {copy(
                    "Não foi possível salvar. Tente novamente.",
                    "Could not save. Please try again.",
                  )}
                </p>
              )}
              {item.description && <p>{item.description}</p>}
              {!!item.tag?.length && (
                <div className="ticket-credits">
                  {item.tag.slice(0, 4).map((t) => (
                    <Link key={t.hash} to={`/search?tag=${t.hash}`}>
                      {t.name}
                    </Link>
                  ))}
                </div>
              )}
              <footer>
                <Link
                  to={episode ? `/media/${item.series_hash}` : `/filme/${hash}`}
                >
                  {episode
                    ? copy("Ver episódios", "Episodes")
                    : copy("Ficha completa", "Full details")}
                  <ArrowUpRight size={17} />
                </Link>
                <Link to={`/explore?hash=${hash}`}>
                  <Orbit size={17} />
                  {copy("Explorar conexões", "Explore connections")}
                </Link>
              </footer>
              {episode && (
                <small>
                  {copy(
                    "A playlist guarda a série. Favoritos e lista guardam este episódio.",
                    "Playlists save the series. Favorites and Watchlist save this episode.",
                  )}
                </small>
              )}
            </div>
          </>
        )}
      </section>
    </main>
  );
}
