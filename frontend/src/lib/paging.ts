import { useInfiniteQuery } from "@tanstack/react-query";

import { apiClient, QueryParams } from "./api";
import { pageFromUrl } from "./utils";

/** Superset of the two backend pagination styles:
 * DRF cursorless (`next` URL) and page-number (`page`/`has_next`). */
export interface AnyPage<T> {
  results: T[];
  count?: number;
  /** DRF cursorless: URL. /watchlist/: plain page number. */
  next?: string | number | null;
  previous?: string | number | null;
  page?: number;
  total_pages?: number;
  has_next?: boolean;
  content?: { hash: string; name: string; cover?: string | null };
}

export function usePagedList<T>(
  key: unknown[],
  path: string,
  params?: QueryParams,
  enabled = true,
) {
  const query = useInfiniteQuery({
    queryKey: key,
    queryFn: ({ pageParam }) =>
      apiClient.get<AnyPage<T>>(path, { ...params, page: pageParam }),
    initialPageParam: 1,
    getNextPageParam: (lastPage: AnyPage<T>) => {
      if (typeof lastPage.has_next === "boolean") {
        return lastPage.has_next ? (lastPage.page ?? 1) + 1 : undefined;
      }
      /* /watchlist/ returns the next page as a bare number. */
      if (typeof lastPage.next === "number") {
        return lastPage.next;
      }
      return pageFromUrl(lastPage.next ?? null);
    },
    enabled,
  });

  const items: T[] = (query.data?.pages ?? []).flatMap(
    (page) => page.results ?? [],
  );

  return { ...query, items, firstPage: query.data?.pages[0] };
}
