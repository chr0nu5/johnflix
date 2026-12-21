import { useQuery } from "@tanstack/react-query";
import {
  CheckCircle2,
  History,
  Lock,
  LogOut,
  Play,
  ShieldCheck,
  Tv2,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { useProfile } from "../components/guards";
import {
  ErrorState,
  Page,
  PageHeading,
} from "../components/PageStates";
import { apiClient } from "../lib/api";
import { useSiteConfig } from "../lib/config";
import { isHiddenMode } from "../lib/hidden";
import type { ProfileActivity } from "../lib/types";

const LOCALE_LABELS: Record<string, string> = {
  en: "English",
  "pt-BR": "Português (Brasil)",
};

export default function Profile() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const { config } = useSiteConfig();
  const { data: profile, isPending, isError, refetch } = useProfile();
  const activity = useQuery({
    queryKey: ["profile-activity"],
    queryFn: () => apiClient.get<ProfileActivity>("/profile/activity/"),
    enabled: Boolean(profile),
  });

  const logout = () => {
    apiClient.logout();
    localStorage.removeItem("is_superuser");
    localStorage.removeItem("hidden");
    navigate("/login");
  };

  return (
    <Page className="account">
      <PageHeading title={t("profile.title")} />

      {isPending ? (
        <div className="space-y-4" aria-hidden="true">
          <div className="skeleton h-40" />
          <div className="skeleton h-24" />
        </div>
      ) : isError || !profile ? (
        <ErrorState onRetry={() => refetch()} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,0.85fr)_minmax(380px,1.15fr)]">
          <div className="flex flex-col gap-6">
            <section className="glass rounded-card p-6">
              <h2 className="mb-4 font-display text-lg font-semibold">
                {t("profile.account")}
              </h2>
              <dl className="grid gap-4 sm:grid-cols-2">
                <InfoRow
                  label={t("profile.username")}
                  value={profile.username}
                />
                <InfoRow label={t("profile.email")} value={profile.email} />
                <InfoRow
                  label={t("profile.name")}
                  value={
                    [profile.first_name, profile.last_name]
                      .filter(Boolean)
                      .join(" ") || undefined
                  }
                />
              </dl>
              <div className="mt-4 flex flex-wrap gap-2">
                {profile.is_superuser ? (
                  <span className="inline-flex items-center gap-1.5 rounded-pill border border-primary/40 bg-primary/15 px-3 py-1 text-xs font-semibold text-primary-hi">
                    <ShieldCheck size={12} aria-hidden="true" />
                    {t("profile.admin")}
                  </span>
                ) : null}
                {isHiddenMode() ? (
                  <span className="inline-flex items-center gap-1.5 rounded-pill border border-primary/40 bg-primary/15 px-3 py-1 text-xs font-semibold text-primary-hi">
                    <Lock size={12} aria-hidden="true" />
                    {t("profile.restrictedActive")}
                  </span>
                ) : null}
              </div>
            </section>

            <section className="glass rounded-card p-6">
              <h2 className="mb-4 font-display text-lg font-semibold">
                {t("profile.language")}
              </h2>
              <div className="flex flex-wrap gap-2">
                {config.locales.available.map((locale) => (
                  <button
                    key={locale}
                    type="button"
                    onClick={() => i18n.changeLanguage(locale)}
                    className={`rounded-pill px-4 py-2 text-sm font-medium transition ${
                      i18n.resolvedLanguage === locale
                        ? "bg-aurora text-white"
                        : "glass text-text-muted hover:text-text"
                    }`}
                  >
                    {LOCALE_LABELS[locale] ?? locale}
                  </button>
                ))}
              </div>
            </section>

            <button
              type="button"
              onClick={logout}
              className="inline-flex w-fit items-center gap-2 rounded-pill border border-danger/40 bg-danger/10 px-6 py-2.5 text-sm font-semibold text-danger transition hover:bg-danger/20"
            >
              <LogOut size={15} aria-hidden="true" />
              {t("nav.logout")}
            </button>
          </div>

          <section className="glass overflow-hidden rounded-card">
            <div className="border-b border-border px-6 py-5">
              <div className="flex items-center gap-3">
                <span className="bg-aurora grid size-10 place-items-center rounded-full text-white shadow-glow">
                  <History size={18} aria-hidden="true" />
                </span>
                <div>
                  <h2 className="font-display text-xl font-semibold">
                    {t("profile.recentlyWatched")}
                  </h2>
                  <p className="text-sm text-text-muted">
                    {t("profile.recentlyWatchedHint")}
                  </p>
                </div>
              </div>

              {activity.data?.summary ? (
                <div className="mt-5 grid grid-cols-3 gap-2">
                  <ActivityStat
                    icon={<Play size={14} aria-hidden="true" />}
                    value={activity.data.summary.titles_started}
                    label={t("profile.started")}
                  />
                  <ActivityStat
                    icon={<CheckCircle2 size={14} aria-hidden="true" />}
                    value={activity.data.summary.completed}
                    label={t("profile.completed")}
                  />
                  <ActivityStat
                    icon={<Tv2 size={14} aria-hidden="true" />}
                    value={activity.data.summary.series_started}
                    label={t("profile.series")}
                  />
                </div>
              ) : null}
            </div>

            <div className="p-3">
              {activity.isPending ? (
                <div className="space-y-2 p-2" aria-hidden="true">
                  {Array.from({ length: 4 }).map((_, index) => (
                    <div key={index} className="skeleton h-20" />
                  ))}
                </div>
              ) : activity.isError ? (
                <div className="p-6 text-center">
                  <p className="text-sm text-text-muted">
                    {t("common.error")}
                  </p>
                  <button
                    type="button"
                    onClick={() => activity.refetch()}
                    className="mt-3 rounded-pill border border-border px-4 py-2 text-xs font-semibold text-text transition hover:border-primary"
                  >
                    {t("common.retry")}
                  </button>
                </div>
              ) : activity.data?.results.length ? (
                <div className="space-y-1">
                  {activity.data.results.map((item) => {
                    const pct = item.progress.duration
                      ? Math.min(
                          (item.progress.time / item.progress.duration) * 100,
                          100,
                        )
                      : 0;
                    return (
                      <Link
                        key={`${item.type}-${item.hash}`}
                        to={item.url}
                        className="group flex items-center gap-3 rounded-xl p-2.5 outline-none transition hover:bg-white/[0.06] focus-visible:bg-white/[0.06]"
                      >
                        <div className="relative aspect-video w-28 shrink-0 overflow-hidden rounded-lg bg-surface">
                          {item.backdrop || item.cover ? (
                            <img
                              src={item.backdrop || item.cover || ""}
                              alt=""
                              loading="lazy"
                              className="h-full w-full object-cover transition duration-500 group-hover:scale-105"
                            />
                          ) : null}
                          <span className="absolute inset-0 grid place-items-center bg-black/20 opacity-0 transition group-hover:opacity-100">
                            <Play
                              size={18}
                              fill="currentColor"
                              aria-hidden="true"
                            />
                          </span>
                          <span className="absolute inset-x-0 bottom-0 h-1 bg-black/60">
                            <span
                              className="bg-aurora block h-full"
                              style={{ width: `${pct}%` }}
                            />
                          </span>
                        </div>
                        <div className="min-w-0">
                          <p className="truncate text-sm font-semibold text-text">
                            {item.title}
                          </p>
                          <p className="mt-1 truncate text-xs text-text-muted">
                            {item.subtitle ||
                              (item.type === "movie"
                                ? t("profile.movie")
                                : t("profile.episode"))}
                          </p>
                          <p className="mt-1 text-[11px] font-medium text-primary-hi">
                            {Math.round(pct)}%
                          </p>
                        </div>
                      </Link>
                    );
                  })}
                </div>
              ) : (
                <p className="p-6 text-center text-sm text-text-muted">
                  {t("profile.noActivity")}
                </p>
              )}
            </div>
          </section>
        </div>
      )}
    </Page>
  );
}

function ActivityStat({
  icon,
  value,
  label,
}: {
  icon: React.ReactNode;
  value: number;
  label: string;
}) {
  return (
    <div className="rounded-xl border border-border bg-black/15 px-3 py-2.5">
      <div className="flex items-center gap-1.5 text-primary-hi">
        {icon}
        <strong className="font-display text-lg">{value}</strong>
      </div>
      <p className="mt-0.5 truncate text-[10px] uppercase tracking-wide text-text-muted">
        {label}
      </p>
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value?: string }) {
  if (!value) {
    return null;
  }
  return (
    <div>
      <dt className="text-xs uppercase tracking-wider text-text-muted">
        {label}
      </dt>
      <dd className="mt-1 text-sm">{value}</dd>
    </div>
  );
}
