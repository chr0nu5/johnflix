import { Portals } from "../components/Portals";
import { useLibraries } from "../lib/experience";
import { Marquee } from "../components/Marquee";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import {
  EmptyState,
  ErrorState,
  Page,
  PageHeading,
} from "../components/PageStates";
import { apiClient } from "../lib/api";
import type { ContentMenuItem } from "../lib/types";

export default function Contents() {
  const { data: sections = [] } = useLibraries();
  const { t } = useTranslation();
  const { data, isPending, isError, refetch } = useQuery<ContentMenuItem[]>({
    queryKey: ["contents-menu"],
    queryFn: () => apiClient.get<ContentMenuItem[]>("/contents/menu/"),
  });

  return (
    <div className="jf-home">
      <Marquee items={sections.flatMap((s) => s.items.slice(0, 1))} />
      <Page className="new-catalogue">
        <PageHeading title={t("contentsPage.title")} />
        {isPending ? (
          <div
            className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3"
            aria-hidden="true"
          >
            {Array.from({ length: 6 }).map((_, index) => (
              <div key={index} className="skeleton h-28" />
            ))}
          </div>
        ) : isError ? (
          <ErrorState onRetry={() => refetch()} />
        ) : !data?.length ? (
          <EmptyState />
        ) : (
          <>
            {sections.length ? (
              <Portals libraries={sections} expanded />
            ) : (
              <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
                {data.map((item) => (
                  <Link
                    key={item.hash}
                    to={`/content/${item.hash}`}
                    className="glass flex h-28 items-center justify-center rounded-card font-display text-lg font-semibold transition hover:border-primary hover:shadow-glow"
                  >
                    {item.name}
                  </Link>
                ))}
              </div>
            )}
            <div className="mt-8 text-center">
              <Link
                to="/contents/all"
                className="text-sm text-text-muted transition hover:text-primary"
              >
                {t("contentsPage.viewAll")}
              </Link>
            </div>
          </>
        )}
      </Page>
    </div>
  );
}
