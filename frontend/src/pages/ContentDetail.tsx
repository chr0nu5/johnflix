import { Marquee } from "../components/Marquee";
import { useLibraries } from "../lib/experience";
import { useCopy, useCatalogLabel } from "../components/Lume";
import { useState } from "react";
import { usePagedList } from "../lib/paging";
import { LoadMore } from "../components/LoadMore";
import { SortSelect } from "../components/SortSelect";
import { ArrowUpRight } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { MediaCard } from "../components/MediaCard";
import { EmptyState, ErrorState, LoadingGrid } from "../components/PageStates";
import { Rail } from "../components/Rail";
import { apiClient } from "../lib/api";
import type { HomeMovie } from "../lib/types";
import { normalizeList } from "../lib/utils";

/**
 * Library page (TV Show / Anime / Courses): cinematic full-bleed header on
 * the library's freshest artwork, continue-watching rail, then the shelf
 * grid of every series.
 */
export default function ContentDetail() {
  const { hash } = useParams<{ hash: string }>();
  const { t } = useTranslation();

  const copy = useCopy();
  const label = useCatalogLabel();
  const [ordering, order] = useState("-created_date");
  const { data: sections, isPending: loading } = useLibraries(hash);
  const section = sections?.[0];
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
    ["content-media-all", hash, ordering],
    `/contents/${hash}/media/all/`,
    { ordering, page_size: 20 },
    !!hash,
  );
  const continueWatching = useQuery({
    queryKey: ["content-continue", hash],
    queryFn: () =>
      apiClient.get<unknown>(`/contents/${hash}/media/continue-watching/`),
    enabled: Boolean(hash),
  });

  const continueItems = normalizeList<HomeMovie>(continueWatching.data).map(
    (item) => ({ ...item, title: item.title || item.name || "" }),
  );
  const name =
    section?.name || firstPage?.content?.name || t("contentsPage.title");
  const picks = section?.items || [];
  return (
    <div className="jf-home pb-28">
      {loading ? (
        <div className="skeleton h-[55svh]" />
      ) : (
        <Marquee key={hash} items={picks} label={name} />
      )}
      <div className="library-index">
        <div>
          <span className="folio">
            {copy("Biblioteca", "Library")} /{" "}
            {firstPage?.count ?? section?.count ?? "—"}
          </span>
          <h2>{label(name)}</h2>
        </div>
        <div>
          <SortSelect
            value={ordering}
            onChange={order}
            options={[
              { value: "-created_date", labelKey: "newest" },
              { value: "created_date", labelKey: "oldest" },
              { value: "name", labelKey: "titleAz" },
              { value: "-name", labelKey: "titleZa" },
              { value: "-date", labelKey: "releaseNew" },
              { value: "date", labelKey: "releaseOld" },
            ]}
          />
          <Link className="jf-link" to={`/content/${hash}/media`}>
            {t("common.seeAll")} <ArrowUpRight size={18} />
          </Link>
        </div>
      </div>
      {continueItems.length > 0 ? (
        <div className="relative z-10 mt-8">
          <Rail title={t("home.continueWatching")} items={continueItems} />
        </div>
      ) : null}

      <div className="library-wall">
        {isPending ? (
          <LoadingGrid />
        ) : isError ? (
          <ErrorState onRetry={() => refetch()} />
        ) : items.length === 0 ? (
          <EmptyState />
        ) : (
          <div
            className="shelf-grid wide grid gap-x-5 gap-y-8"
            style={{
              gridTemplateColumns:
                "repeat(auto-fill, minmax(min(300px,100%), 1fr))",
            }}
          >
            {items.map((item) => (
              <MediaCard
                key={item.hash}
                item={{
                  ...item,
                  title: item.title || item.name || "",
                  backdrop: item.backdrop || item.preview_episode?.cover,
                  library: name,
                }}
                to={`/media/${item.hash}`}
                variant="wide"
              />
            ))}
          </div>
        )}
        <LoadMore
          hasNextPage={!!hasNextPage}
          isFetchingNextPage={isFetchingNextPage}
          onClick={() => fetchNextPage()}
        />
      </div>
    </div>
  );
}
