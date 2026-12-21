import { useQuery } from "@tanstack/react-query";
import { Marquee } from "../components/Marquee";
import { apiClient } from "../lib/api";
import { normalizeList } from "../lib/utils";
import type { GenreTag } from "../lib/types";
import {
  ChevronDown,
  GalleryHorizontal,
  LayoutGrid,
  Search,
} from "lucide-react";

import { useCopy, useCatalogLabel } from "../components/Lume";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { LoadMore } from "../components/LoadMore";
import { CoverGrid } from "../components/MediaCard";
import {
  EmptyState,
  ErrorState,
  LoadingGrid,
  Page,
} from "../components/PageStates";
import { ListToolbar, SortSelect } from "../components/SortSelect";
import { usePagedList } from "../lib/paging";
import type { HomeMovie } from "../lib/types";

const SORT_OPTIONS = [
  { value: "-created_date", labelKey: "newest" },
  { value: "created_date", labelKey: "oldest" },
  { value: "title", labelKey: "titleAz" },
  { value: "-title", labelKey: "titleZa" },
  { value: "-date", labelKey: "releaseNew" },
  { value: "date", labelKey: "releaseOld" },
  { value: "-views", labelKey: "mostViewed" },
  { value: "-duration", labelKey: "durationLong" },
  { value: "duration", labelKey: "durationShort" },
];

export default function Movies() {
  const { t } = useTranslation();
  const copy = useCopy();
  const label = useCatalogLabel();
  const [posters, setPosters] = useState(
    () => localStorage.getItem("jf_movie_layout") === "poster",
  );
  const [sort, setOrdering] = useState("-created_date");
  const [expanded, expand] = useState(false);

  const [term, type] = useState("");
  const [search, submit] = useState("");
  const ordering = !search && sort === "relevance" ? "-created_date" : sort;
  const [genre, filter] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => {
      if (term.trim() && !search) setOrdering("relevance");
      submit(term.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [term, search]);
  const { data: genres } = useQuery({
    queryKey: ["genres", "facets"],
    queryFn: () => apiClient.get<unknown>("/genres/"),
    staleTime: 1800000,
  });
  const { data: picks, isPending: picking } = useQuery({
    queryKey: ["movies", "marquee"],
    queryFn: () =>
      apiClient.get<unknown>("/movies/", { ordering: "-views", page_size: 14 }),
    staleTime: 300000,
  });
  const highlights = normalizeList<HomeMovie>(picks).filter(
    (i) => i.backdrop || i.cover,
  );
  const {
    items,
    firstPage,
    isPending,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = usePagedList<HomeMovie>(["movies", ordering, genre, search], "/movies/", {
    ordering,
    genre,
    search,
  });

  return (
    <div className="jf-home">
      {!picking ? (
        <Marquee
          items={highlights}
          label={copy("Filmes  /  Mais vistos", "Movies  /  Most watched")}
        />
      ) : (
        <div className="skeleton h-[55svh]" />
      )}
      <Page className="new-catalogue">
        <ListToolbar title={t("moviesPage.title")}>
          <label className="index-search">
            <Search size={16} />
            <input
              type="search"
              value={term}
              onChange={(e) => type(e.target.value)}
              placeholder={copy("Buscar nos filmes", "Search movies")}
              aria-label={copy("Buscar nos filmes", "Search movies")}
            />
          </label>
          <div className="layout-switch">
            {([true, false] as const).map((p) => (
              <button
                key={String(p)}
                aria-label={
                  p ? copy("Pôsteres", "Posters") : copy("Cenas", "Stills")
                }
                aria-pressed={p === posters}
                onClick={() => {
                  setPosters(p);
                  localStorage.setItem(
                    "jf_movie_layout",
                    p ? "poster" : "wide",
                  );
                }}
              >
                {p ? <LayoutGrid size={17} /> : <GalleryHorizontal size={17} />}
              </button>
            ))}
          </div>

          <SortSelect
            value={ordering}
            options={
              search
                ? [
                    { value: "relevance", labelKey: "bestMatch" },
                    ...SORT_OPTIONS,
                  ]
                : SORT_OPTIONS
            }
            onChange={setOrdering}
          />
        </ListToolbar>
        <div className="facet-bar">
          <nav
            className="filters"
            data-expanded={expanded}
            aria-label={copy("Gêneros", "Genres")}
          >
            <button aria-pressed={!genre} onClick={() => filter("")}>
              {copy("Todos", "All")}
            </button>
            {normalizeList<GenreTag>(genres).map((g) => (
              <button
                key={g.hash}
                aria-pressed={g.hash === genre}
                onClick={() => filter(genre === g.hash ? "" : g.hash)}
              >
                {label(g.name)}
              </button>
            ))}
          </nav>
          <button
            className="jf-round"
            aria-expanded={expanded}
            aria-label={copy("Mostrar todos os gêneros", "Show all genres")}
            onClick={() => expand(!expanded)}
          >
            <ChevronDown size={17} />
          </button>
        </div>
        <div className="print-count folio" aria-live="polite">
          {firstPage?.count ?? "—"}{" "}
          {firstPage?.count === 1
            ? copy("filme", "movie")
            : copy("filmes", "movies")}
        </div>
        {isPending ? (
          <LoadingGrid />
        ) : isError ? (
          <ErrorState onRetry={() => refetch()} />
        ) : items.length === 0 ? (
          <EmptyState />
        ) : (
          <>
            <CoverGrid items={items} variant={posters ? "poster" : "wide"} />
            <LoadMore
              hasNextPage={Boolean(hasNextPage)}
              isFetchingNextPage={isFetchingNextPage}
              onClick={() => fetchNextPage()}
            />
          </>
        )}
      </Page>
    </div>
  );
}
