import { Exhibition } from "../components/Lume";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { BillboardRail } from "../components/BillboardRail";
import {
  EmptyState,
  ErrorState,
  Page,
  PageHeading,
  RailSkeleton,
} from "../components/PageStates";
import { apiClient } from "../lib/api";
import type { DynamicCollection } from "../lib/types";
import { normalizeList } from "../lib/utils";

/** Current inferred franchises and curated public playlists. */
export default function Collections() {
  const { t } = useTranslation();
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["discovery-collections"],
    queryFn: () => apiClient.get<unknown>("/discovery/collections/"),
  });

  const collections = normalizeList<DynamicCollection>(data).filter(
    (collection) => collection.items?.length,
  );

  return (
    <Page className="px-0">
      <Exhibition collections={collections} />
      <div className="px-[4vw]">
        <PageHeading title={t("collections.title")} />
      </div>
      {isPending ? (
        <>
          <RailSkeleton />
          <RailSkeleton />
        </>
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : collections.length === 0 ? (
        <EmptyState message={t("collections.empty")} />
      ) : (
        collections.map((collection) => (
          <BillboardRail
            key={collection.id}
            title={collection.title.replace(/^Collection:\s*/i, "")}
            items={collection.items}
            total={collection.total}
            seeAllTo={collection.see_all ?? `/browse/${collection.id}`}
          />
        ))
      )}
    </Page>
  );
}
