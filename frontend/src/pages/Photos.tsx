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
import type { PhotoGallerySummary } from "../lib/types";

const SORT_OPTIONS = [
  { value: "-created_date", labelKey: "newest" },
  { value: "created_date", labelKey: "oldest" },
  { value: "title", labelKey: "titleAz" },
  { value: "-title", labelKey: "titleZa" },
  { value: "-photo_count", labelKey: "mostPhotos" },
  { value: "-views", labelKey: "mostViewed" },
];

function galleryId(gallery: PhotoGallerySummary): string {
  return String(gallery.hash ?? gallery.id ?? "");
}

function galleryCover(gallery: PhotoGallerySummary): string | null {
  return gallery.cover ?? gallery.photos?.[0]?.photo ?? null;
}

export default function Photos() {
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
  } = usePagedList<PhotoGallerySummary>(
    ["photo-galleries", ordering],
    "/photo-galleries/",
    { ordering },
  );

  return (
    <Page>
      <ListToolbar title={t("photosPage.title")}>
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
            className="photo-wall grid gap-4"
            style={{
              gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))",
            }}
          >
            {items.map((gallery) => {
              const cover = galleryCover(gallery);
              const count = gallery.photo_count ?? gallery.photos?.length;
              return (
                <Link
                  key={galleryId(gallery)}
                  to={`/photos/${galleryId(gallery)}`}
                  className="group block"
                >
                  <div className="relative aspect-square overflow-hidden rounded-card border border-border bg-surface transition duration-300 group-hover:scale-[1.03] group-hover:shadow-glow">
                    {cover ? (
                      <img
                        src={cover}
                        alt={gallery.title}
                        loading="lazy"
                        className="h-full w-full object-cover"
                      />
                    ) : (
                      <div className="flex h-full items-center justify-center p-3 text-center font-display text-sm text-text-muted">
                        {gallery.title}
                      </div>
                    )}
                  </div>
                  <p className="mt-2 truncate text-sm text-text-muted transition group-hover:text-text">
                    {gallery.title}
                  </p>
                  {typeof count === "number" ? (
                    <p className="text-xs text-text-muted/70">
                      {t("photosPage.photos", { count })}
                    </p>
                  ) : null}
                </Link>
              );
            })}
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
