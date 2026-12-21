import { Link, useSearchParams } from "react-router";
import { ArrowUpRight, Heart, Bookmark, ListMusic } from "lucide-react";
import { Marquee } from "../components/Marquee";
import { Art, useCopy } from "../components/Lume";
import { useLibraries } from "../lib/experience";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { LoadMore } from "../components/LoadMore";
import { CoverGrid } from "../components/MediaCard";
import { ErrorState, LoadingGrid, Page } from "../components/PageStates";
import { ListToolbar, SortSelect } from "../components/SortSelect";
import { usePagedList } from "../lib/paging";
import type { HomeMovie } from "../lib/types";

const SORT_OPTIONS = [
  { value: "", labelKey: "recentlyAdded" },
  { value: "title", labelKey: "titleAz" },
  { value: "-title", labelKey: "titleZa" },
  { value: "-date", labelKey: "releaseNew" },
  { value: "date", labelKey: "releaseOld" },
  { value: "-duration", labelKey: "durationLong" },
  { value: "duration", labelKey: "durationShort" },
];

export default function Watchlist() {
  const { t } = useTranslation();
  const [ordering, setOrdering] = useState("");

  const copy = useCopy();
  const [params, set] = useSearchParams();
  const kind = params.get("type") || "";
  const favorites = kind === "favorites";
  const filters = [
    ["", copy("Tudo", "All")],
    ["movie", copy("Filmes", "Movies")],
    ["media", copy("Séries", "Series")],
    ["episode", copy("Episódios", "Episodes")],
    ["favorites", copy("Favoritos", "Favorites")],
  ];
  const { data: libraries = [] } = useLibraries();
  const {
    items,
    firstPage,
    isPending,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = usePagedList<HomeMovie>(
    favorites ? ["favorites"] : ["watchlist", ordering, kind],
    favorites ? "/favorites/" : "/watchlist/",
    favorites ? {} : { ordering, type: kind },
  );
  const count = firstPage?.count;
  return (
    <div className="jf-home vault">
      {!!items.length && (
        <Marquee
          key={kind + ordering}
          items={items}
          label={
            favorites
              ? copy("Favoritos", "Favorites")
              : copy("Na sua lista", "From your list")
          }
        />
      )}
      <Page className={items.length ? "new-catalogue" : ""}>
        <ListToolbar title={t("watchlist.title")}>
          <Link to="/my-playlists" className="jf-link">
            <ListMusic size={18} />
            {copy("Minhas playlists", "My playlists")}
          </Link>
          {!favorites && (
            <SortSelect
              value={ordering}
              options={SORT_OPTIONS}
              onChange={setOrdering}
            />
          )}
        </ListToolbar>
        <nav className="filters" aria-label={t("watchlist.title")}>
          {filters.map(([value, name]) => (
            <button
              key={name}
              aria-pressed={kind === value}
              onClick={() =>
                set(value ? { type: value } : {}, { preventScrollReset: true })
              }
            >
              {value === "favorites" && <Heart size={15} />}
              {name} {kind === value && count != null && <small>{count}</small>}
            </button>
          ))}
        </nav>
        {isPending ? (
          <LoadingGrid />
        ) : isError ? (
          <ErrorState onRetry={() => refetch()} />
        ) : !items.length ? (
          <section className="vault-empty">
            <div>
              {favorites ? <Heart /> : <Bookmark />}
              <h2>
                {favorites
                  ? copy("O que fica com você?", "What stays with you?")
                  : copy("Sua próxima sessão", "Your next screening")}
              </h2>
              <p>
                {favorites
                  ? copy(
                      "Marque o coração antes de assistir para guardar um favorito.",
                      "Tap the heart before playback to save a favorite.",
                    )
                  : copy(
                      "Use o marcador em qualquer título para encontrá-lo aqui.",
                      "Bookmark a title and find it here.",
                    )}
              </p>
              <Link className="jf-play" to="/explore">
                {t("nav.explore")}
                <ArrowUpRight size={18} />
              </Link>
            </div>
            <div className="fan">
              {libraries
                .flatMap((l) => l.items.slice(0, 2))
                .slice(0, 3)
                .map((i) => (
                  <Link
                    key={i.hash}
                    to={`/media/${i.hash}`}
                    aria-label={i.title}
                  >
                    <Art item={{ ...i, backdrop: null }} />
                  </Link>
                ))}
            </div>
          </section>
        ) : (
          <>
            <CoverGrid
              items={items}
              favorites={favorites}
              variant={kind === "episode" ? "wide" : "poster"}
            />
            <LoadMore
              hasNextPage={!!hasNextPage}
              isFetchingNextPage={isFetchingNextPage}
              onClick={() => fetchNextPage()}
            />
          </>
        )}
      </Page>
    </div>
  );
}
