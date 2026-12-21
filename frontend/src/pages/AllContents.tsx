import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { LoadMore } from "../components/LoadMore";
import {
  EmptyState,
  ErrorState,
  LoadingGrid,
  Page,
} from "../components/PageStates";
import { ListToolbar, SortSelect } from "../components/SortSelect";
import { usePagedList } from "../lib/paging";
import type { ContentSummary } from "../lib/types";

const SORT_OPTIONS = [
  { value: "-created_date", labelKey: "newest" },
  { value: "created_date", labelKey: "oldest" },
  { value: "name", labelKey: "titleAz" },
  { value: "-name", labelKey: "titleZa" },
];

export default function AllContents() {
  const { t } = useTranslation();
  const [ordering, setOrdering] = useState("-created_date");
  const {
    items,
    isPending,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = usePagedList<ContentSummary>(
    ["contents-all", ordering],
    "/contents/all/",
    { page_size: 20, ordering },
  );

  return (
    <Page>
      <ListToolbar title={t("nav.allContents")}>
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
              gridTemplateColumns: "repeat(auto-fill, minmax(min(300px,100%), 1fr))",
            }}
          >
            {items.map((item) => (
              <Link
                key={item.hash}
                to={`/content/${item.hash}`}
                className="group block"
              >
                <div className="relative aspect-video overflow-hidden tile">
                  {item.cover ? (
                    <img
                      src={item.cover}
                      alt={item.name}
                      loading="lazy"
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center p-3 text-center font-display text-sm text-text-muted">
                      {item.name}
                    </div>
                  )}
                </div>
                <p className="mt-2 truncate text-sm text-text-muted transition group-hover:text-text">
                  {item.name}
                </p>
              </Link>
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
