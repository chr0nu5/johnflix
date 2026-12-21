import { Moods, useCopy } from "../components/Lume";
import { useQuery } from "@tanstack/react-query";
import { Search as SearchIcon, UserRound, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { CoverGrid } from "../components/MediaCard";
import {
  EmptyState,
  ErrorState,
  LoadingGrid,
  Page,
  PageHeading,
} from "../components/PageStates";
import { SortSelect } from "../components/SortSelect";
import { apiClient } from "../lib/api";
import type { SearchItem } from "../lib/types";
import { normalizeList } from "../lib/utils";

const SEARCH_SORT_OPTIONS = [
  { value: "", labelKey: "bestMatch" },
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

interface FacetRow {
  hash: string;
  name: string;
}

/**
 * Server-backed facets: every genre as a toggle chip, plus a remote
 * cast/crew search whose picks become removable chips. Selection lives in
 * the URL (?genre=&tag= CSV), so player X-Ray links land pre-filtered.
 */
function SearchFacets({
  selectedGenres,
  selectedTags,
  onToggle,
}: {
  selectedGenres: string[];
  selectedTags: string[];
  onToggle: (name: "genre" | "tag", hash: string) => void;
}) {
  const { t } = useTranslation();
  const [tagQuery, setTagQuery] = useState("");

  const { data: genresData } = useQuery({
    queryKey: ["genres", "facets"],
    queryFn: () => apiClient.get<unknown>("/genres/"),
    staleTime: 30 * 60 * 1000,
  });
  const genres = normalizeList<FacetRow>(genresData);

  const { data: tagsData, isFetching: tagsFetching } = useQuery({
    queryKey: ["tags", "facet-search", tagQuery],
    queryFn: () => apiClient.get<unknown>("/tags/", { search: tagQuery }),
    enabled: tagQuery.trim().length >= 2,
    staleTime: 5 * 60 * 1000,
  });
  const tagResults = normalizeList<FacetRow>(tagsData);

  /* Remember names of chosen tags so chips stay labeled between queries. */
  const [tagNames, setTagNames] = useState<Record<string, string>>({});

  return (
    <div className="mb-8 space-y-4">
      {genres.length ? (
        <ul className="no-scrollbar flex gap-2 overflow-x-auto pb-1">
          {genres.map((row) => {
            const active = selectedGenres.includes(row.hash);
            return (
              <li key={row.hash} className="shrink-0">
                <button
                  type="button"
                  onClick={() => onToggle("genre", row.hash)}
                  aria-pressed={active}
                  className={`rounded-pill px-4 py-1.5 text-[13px] font-medium transition ${
                    active
                      ? "bg-aurora text-white shadow-glow"
                      : "glass text-text-muted hover:text-text"
                  }`}
                >
                  {row.name}
                </button>
              </li>
            );
          })}
        </ul>
      ) : null}

      <div className="flex flex-wrap items-center gap-2">
        <div className="relative">
          <UserRound
            size={14}
            aria-hidden="true"
            className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-text-muted"
          />
          <input
            type="search"
            value={tagQuery}
            onChange={(event) => setTagQuery(event.target.value)}
            placeholder={t("searchPage.castPlaceholder")}
            aria-label={t("searchPage.castPlaceholder")}
            className="glass w-64 rounded-pill py-2 pl-9 pr-4 text-[13px] text-text outline-none transition placeholder:text-text-muted/70 focus:border-primary"
          />
        </div>

        {tagQuery.trim().length >= 2 &&
          (tagsFetching ? (
            <span className="text-xs text-text-muted">
              {t("palette.searching")}
            </span>
          ) : (
            tagResults.slice(0, 8).map((row) => {
              const active = selectedTags.includes(row.hash);
              if (active) return null;
              return (
                <button
                  key={row.hash}
                  type="button"
                  onClick={() => {
                    setTagNames((prev) => ({ ...prev, [row.hash]: row.name }));
                    onToggle("tag", row.hash);
                    setTagQuery("");
                  }}
                  className="glass rounded-pill px-3.5 py-1.5 text-[13px] text-text-muted transition hover:border-[var(--color-primary)] hover:text-text"
                >
                  + {row.name}
                </button>
              );
            })
          ))}

        {selectedTags.map((hash) => (
          <button
            key={hash}
            type="button"
            onClick={() => onToggle("tag", hash)}
            className="bg-aurora inline-flex items-center gap-1.5 rounded-pill px-3.5 py-1.5 text-[13px] font-medium text-white shadow-glow"
          >
            {tagNames[hash] ?? t("searchPage.selectedTag")}
            <X size={12} aria-hidden="true" />
          </button>
        ))}
      </div>
    </div>
  );
}

export default function Search() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();

  const copy = useCopy();
  const kind = searchParams.get("type") || "";
  const page = Number(searchParams.get("page")) || 1;
  const genre = searchParams.get("genre") ?? "";
  const tag = searchParams.get("tag") ?? "";
  const ordering = searchParams.get("ordering") ?? "";
  /* `search` is the legacy/canonical param (palette and X-Ray links use it);
   * `q` is accepted for convenience. */
  const urlQuery = searchParams.get("search") ?? searchParams.get("q") ?? "";

  const [input, setInput] = useState(urlQuery);
  const [query, setQuery] = useState(urlQuery);

  /* External navigation (palette "see all", genre/tag links) while mounted. */
  useEffect(() => {
    setInput(urlQuery);
    setQuery(urlQuery);
  }, [urlQuery]);

  /* Debounce typing into the effective query + keep it in the URL. */
  useEffect(() => {
    if (input.trim() === urlQuery) return;
    const handle = window.setTimeout(() => {
      setQuery(input.trim());
      setSearchParams(
        (params) => {
          const next = new URLSearchParams(params);
          next.delete("page");
          next.delete("q");
          if (input.trim()) {
            next.set("search", input.trim());
          } else {
            next.delete("search");
          }
          return next;
        },
        { replace: true },
      );
    }, 350);
    return () => window.clearTimeout(handle);
  }, [input, urlQuery, setSearchParams]);

  const active = Boolean(query || genre || tag || kind);

  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["search", query, genre, tag, ordering, kind, page],
    queryFn: () =>
      apiClient.get<unknown>("/search/", {
        search: query || undefined,
        genre: genre || undefined,
        tag: tag || undefined,
        ordering: ordering || undefined,
        page_size: 30,
        page,
        type: kind || undefined,
      }),
    enabled: active,
  });

  const setOrdering = (value: string) => {
    setSearchParams(
      (params) => {
        const next = new URLSearchParams(params);
        next.delete("page");
        if (value) next.set("ordering", value);
        else next.delete("ordering");
        return next;
      },
      { replace: true },
    );
  };

  const results = normalizeList<SearchItem>(data);
  const meta = data as { count?: number; has_next?: boolean } | undefined;
  const setParam = (key: string, value: string) => {
    const next = new URLSearchParams(searchParams);
    next.delete("page");
    if (value) next.set(key, value);
    else next.delete(key);
    setSearchParams(next);
    window.scrollTo(0, 0);
  };

  const selectedGenres = genre ? genre.split(",").filter(Boolean) : [];
  const selectedTags = tag ? tag.split(",").filter(Boolean) : [];

  const setCsvParam = (name: "genre" | "tag", values: string[]) => {
    setSearchParams(
      (params) => {
        const next = new URLSearchParams(params);
        next.delete("page");
        if (values.length) next.set(name, values.join(","));
        else next.delete(name);
        return next;
      },
      { replace: true },
    );
  };

  const toggleValue = (name: "genre" | "tag", hash: string) => {
    const current = name === "genre" ? selectedGenres : selectedTags;
    setCsvParam(
      name,
      current.includes(hash)
        ? current.filter((value) => value !== hash)
        : [...current, hash],
    );
  };

  return (
    <Page className="search-page">
      <PageHeading title={t("searchPage.title")} />
      <Link
        className="jf-link mb-5"
        to={`/pulso?q=${encodeURIComponent(query || "90 min")}`}
      >
        Astra · {t("nav.explore")} “{query || "90 min"}” →
      </Link>

      <div className="search-field relative mb-6 max-w-2xl">
        <SearchIcon
          size={18}
          aria-hidden="true"
          className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-text-muted"
        />
        <input
          type="search"
          autoFocus
          value={input}
          onChange={(event) => setInput(event.target.value)}
          placeholder={t("searchPage.placeholder")}
          aria-label={t("searchPage.title")}
          className="glass w-full rounded-pill py-3.5 pl-11 pr-5 text-sm text-text outline-none transition placeholder:text-text-muted/70 focus:border-primary"
        />
      </div>

      <div className="jf-controls">
        {[
          ["", copy("Tudo", "All")],
          ["movie", t("nav.movies")],
          ["episode", copy("Episódios", "Episodes")],
          ["media", copy("Séries", "Series")],
          ["content", t("nav.libraries")],
        ].map(([key, name]) => (
          <button
            key={key}
            aria-pressed={key === kind}
            onClick={() => setParam("type", key)}
          >
            {name}
          </button>
        ))}
      </div>
      <SearchFacets
        selectedGenres={selectedGenres}
        selectedTags={selectedTags}
        onToggle={toggleValue}
      />

      {!active ? (
        <Moods />
      ) : isPending ? (
        <LoadingGrid />
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : results.length === 0 ? (
        <EmptyState
          action={{
            to: "/pulso?q=" + encodeURIComponent(query),
            label: copy("Pedir à Astra", "Ask Astra"),
          }}
          message={t("searchPage.noResults", { query })}
        />
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-text-muted">
              {t("common.results", { count: meta?.count ?? results.length })}
            </p>
            <SortSelect
              value={ordering}
              options={SEARCH_SORT_OPTIONS}
              onChange={setOrdering}
            />
          </div>
          <CoverGrid items={results} />
          {(page > 1 || meta?.has_next) && (
            <div className="jf-controls mt-6">
              {page > 1 && (
                <button onClick={() => setParam("page", String(page - 1))}>
                  ←
                </button>
              )}
              {page}
              {meta?.has_next && (
                <button onClick={() => setParam("page", String(page + 1))}>
                  →
                </button>
              )}
            </div>
          )}
        </>
      )}
    </Page>
  );
}
