import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { LoadMore } from "../components/LoadMore";
import { MediaCard } from "../components/MediaCard";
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
  { value: "name", labelKey: "titleAz" },
  { value: "-name", labelKey: "titleZa" },
  { value: "-date", labelKey: "releaseNew" },
  { value: "date", labelKey: "releaseOld" },
];

export default function AllContentMedia() {
  const { hash } = useParams<{ hash: string }>();
  const { t } = useTranslation();
  const [ordering, setOrdering] = useState("-created_date");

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
    { page_size: 20, ordering },
    Boolean(hash),
  );

  return (
    <Page>
      <ListToolbar
        title={firstPage?.content?.name ?? t("contentsPage.title")}
      >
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
          <div
            className="grid gap-4"
            style={{
              gridTemplateColumns: "repeat(auto-fill, minmax(176px, 1fr))",
            }}
          >
            {items.map((item) => (
              <MediaCard
                key={item.hash}
                item={item}
                to={`/media/${item.hash}`}
              />
            ))}
          </div>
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
