import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { Lightbox } from "../components/Lightbox";
import {
  EmptyState,
  ErrorState,
  Page,
  PageHeading,
} from "../components/PageStates";
import { apiClient } from "../lib/api";
import type { PhotoGalleryDetail as GalleryDetail } from "../lib/types";

export default function PhotoGalleryDetail() {
  const { galleryId } = useParams<{ galleryId: string }>();
  const { t } = useTranslation();
  const [lightboxIndex, setLightboxIndex] = useState<number | null>(null);

  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["photo-gallery", galleryId],
    queryFn: () =>
      apiClient.get<GalleryDetail>(`/photo-galleries/${galleryId}/`),
    enabled: Boolean(galleryId),
  });

  return (
    <Page>
      <Link
        to="/photos"
        className="mb-6 inline-flex items-center gap-2 text-sm text-text-muted transition hover:text-text"
      >
        <ArrowLeft size={16} aria-hidden="true" />
        {t("common.back")}
      </Link>

      {isPending ? (
        <div
          className="photo-wall grid gap-3"
          style={{
            gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))",
          }}
          aria-hidden="true"
        >
          {Array.from({ length: 12 }).map((_, index) => (
            <div key={index} className="skeleton aspect-square" />
          ))}
        </div>
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : (
        <>
          <PageHeading title={data.title} />
          {data.photos.length === 0 ? (
            <EmptyState />
          ) : (
            <div
              className="photo-wall grid gap-3"
              style={{
                gridTemplateColumns: "repeat(auto-fill, minmax(200px, 1fr))",
              }}
            >
              {data.photos.map((photo, photoIndex) => (
                <button
                  key={photo.id}
                  type="button"
                  onClick={() => setLightboxIndex(photoIndex)}
                  aria-label={t("lightbox.openPhoto", {
                    number: photoIndex + 1,
                  })}
                  className="group block overflow-hidden rounded-card border border-border outline-none transition focus-visible:border-primary"
                >
                  <img
                    src={photo.photo}
                    alt=""
                    loading="lazy"
                    className="aspect-square w-full object-cover transition duration-300 group-hover:scale-105"
                  />
                </button>
              ))}
            </div>
          )}

          <Lightbox
            photos={data.photos}
            index={lightboxIndex}
            onNavigate={setLightboxIndex}
            onClose={() => setLightboxIndex(null)}
          />
        </>
      )}
    </Page>
  );
}
