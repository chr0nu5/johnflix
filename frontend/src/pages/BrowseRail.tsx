import { catalogCopy } from "../lib/catalogCopy";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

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
  { value: "", labelKey: "curated" },
  { value: "title", labelKey: "titleAz" },
  { value: "-title", labelKey: "titleZa" },
  { value: "-date", labelKey: "releaseNew" },
  { value: "date", labelKey: "releaseOld" },
  { value: "-rating", labelKey: "topRated" },
];

/** Paginated full view of a home extra_rail (GET /browse/:railId/). */
export default function BrowseRail() {
  const { railId } = useParams<{ railId: string }>();
  const { t, i18n } = useTranslation();
  const [ordering, setOrdering] = useState("");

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
    ["browse-rail", railId, ordering],
    `/browse/${railId}/`,
    ordering ? { page_size: 40, ordering } : { page_size: 40 },
    Boolean(railId),
  );

  const title =
    (firstPage as { title?: string } | undefined)?.title ??
    t("browsePage.title");

  return (
    <Page>
      <ListToolbar title={catalogCopy(title, i18n.language)}>
        <SortSelect
          value={ordering}
          options={SORT_OPTIONS}
          onChange={setOrdering}
        />
      </ListToolbar>
      {isPending ? (
        <LoadingGrid />
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : items.length === 0 ? (
        <EmptyState />
      ) : (
        <>
          <CoverGrid items={items} />
          <LoadMore
            hasNextPage={Boolean(hasNextPage)}
            isFetchingNextPage={isFetchingNextPage}
            onClick={() => fetchNextPage()}
          />
        </>
      )}
    </Page>
  );
}
