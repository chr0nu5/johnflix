import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { LoadMore } from "../components/LoadMore";
import {
  EmptyState,
  ErrorState,
  Page,
} from "../components/PageStates";
import { ListToolbar, SortSelect } from "../components/SortSelect";
import { usePagedList } from "../lib/paging";
import type { GenreTag } from "../lib/types";

const SORT_OPTIONS = [
  { value: "name", labelKey: "titleAz" },
  { value: "-name", labelKey: "titleZa" },
  { value: "-created_date", labelKey: "newest" },
  { value: "created_date", labelKey: "oldest" },
];

export function TaxonomyPage({
  titleKey,
  endpoint,
  queryParam,
}: {
  titleKey: string;
  endpoint: string;
  queryParam: "genre" | "tag";
}) {
  const { t } = useTranslation();
  const [ordering, setOrdering] = useState("name");
  const {
    items,
    isPending,
    isError,
    refetch,
    hasNextPage,
    isFetchingNextPage,
    fetchNextPage,
  } = usePagedList<GenreTag>([endpoint, ordering], endpoint, { ordering });

  return (
    <Page>
      <ListToolbar title={t(titleKey)}>
        <SortSelect
          value={ordering}
          options={SORT_OPTIONS}
          onChange={setOrdering}
        />
      </ListToolbar>
      {isPending ? (
        <div className="flex flex-wrap gap-3" aria-hidden="true">
          {Array.from({ length: 18 }).map((_, index) => (
            <div
              key={index}
              className="skeleton h-10 w-28"
              style={{ borderRadius: 999 }}
            />
          ))}
        </div>
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : items.length === 0 ? (
        <EmptyState />
      ) : (
        <>
          <div className="flex flex-wrap gap-3">
            {items.map((item) => (
              <Link
                key={item.hash}
                to={`/search?${queryParam}=${item.hash}`}
                className="glass rounded-pill px-5 py-2 text-sm font-medium text-text-muted transition hover:border-primary hover:text-primary-hi"
              >
                {item.name}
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

export default function Genres() {
  return (
    <TaxonomyPage
      titleKey="genresPage.title"
      endpoint="/genres/"
      queryParam="genre"
    />
  );
}
