import { catalogCopy } from "../lib/catalogCopy";
import { ArrowUpRight, Dices } from "lucide-react";
import { Moods, useCopy } from "../components/Lume";
import { Marquee } from "../components/Marquee";
import { Portals } from "../components/Portals";
import { useLibraries } from "../lib/experience";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { BillboardRail } from "../components/BillboardRail";
import { CoverageRing } from "../components/CoverageRing";
import { MoodChips } from "../components/MoodChips";
import { ErrorState, RailSkeleton } from "../components/PageStates";
import { Rail } from "../components/Rail";
import { ResumeStrip } from "../components/ResumeStrip";
import { SpotlightRail } from "../components/SpotlightRail";
import { apiClient } from "../lib/api";
import type {
  HomeFeed,
  HomeMovie,
  HomePlaylist,
  SurprisePick,
} from "../lib/types";
import { normalizeList, playTarget } from "../lib/utils";

async function fetchHomeFeed(): Promise<HomeFeed> {
  try {
    return await apiClient.get<HomeFeed>("/home/feed/");
  } catch {
    /* Legacy fallback: rebuild the feed from the individual endpoints. */
    const [recentlyAdded, continueWatching, recommended, playlists] =
      await Promise.all([
        apiClient.get<unknown>("/movies/recently-added/").catch(() => []),
        apiClient.get<unknown>("/movies/continue-watching/").catch(() => []),
        apiClient.get<unknown>("/movies/recommended/").catch(() => []),
        apiClient.get<unknown>("/playlists/").catch(() => []),
      ]);
    return {
      version: "fallback",
      generated_at: new Date().toISOString(),
      rails: {
        recently_added: normalizeList<HomeMovie>(recentlyAdded),
        continue_watching: normalizeList<HomeMovie>(continueWatching),
        recommended: normalizeList<HomeMovie>(recommended),
        playlists: normalizeList<HomePlaylist>(playlists),
      },
    };
  }
}

function SurpriseButton() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);

  const surprise = async () => {
    if (busy) return;
    setBusy(true);
    try {
      const data = await apiClient.get<SurprisePick>("/discovery/surprise/");
      if (data.pick) {
        navigate(playTarget(data.pick));
        apiClient
          .post("/signals/", {
            signals: [{ type: "surprise_accept", hash: data.pick.hash }],
          })
          .catch(() => {});
      } else navigate("/explore");
    } catch {
      navigate("/explore");
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      onClick={surprise}
      disabled={busy}
      className="roulette"
    >
      <Dices size={21} aria-hidden="true" />
      {busy ? t("home.surprising") : t("home.surpriseMe")}
    </button>
  );
}

export default function Home() {
  const copy = useCopy();
  const { data: libraries = [] } = useLibraries();
  const { t, i18n } = useTranslation();
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["home-feed"],
    queryFn: fetchHomeFeed,
    staleTime: 60 * 1000,
    refetchInterval: 5 * 60 * 1000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
  });

  if (isPending) {
    return (
      <div>
        <div className="skeleton h-[60vh] w-full rounded-none" />
        <div className="pt-10">
          <RailSkeleton />
          <RailSkeleton />
        </div>
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="pt-24">
        <ErrorState onRetry={() => refetch()} />
      </div>
    );
  }

  const rails = data.rails;
  const films = [data.hero, ...rails.recommended, ...rails.recently_added]
    .filter((item): item is HomeMovie => !!item && !!item.backdrop)
    .filter((item, i, all) => all.findIndex((m) => m.hash === item.hash) === i)
    .slice(0, 5);
  const channels = libraries.filter((l) => l.items.length);
  const highlights = channels.map(
    (l) => l.items.find((i) => i.backdrop) || l.items[0],
  );
  const options = [
    films[0] || data.hero,
    ...highlights.slice(0, 3),
    ...films.slice(1),
    ...rails.recently_added,
    ...rails.recommended,
    ...rails.continue_watching,
  ].filter((x): x is HomeMovie => !!x);
  const mix = Array.from({ length: 4 }, (_, n) => [
    rails.recommended[n],
    ...channels.map((l) => l.items[n + 1]),
  ])
    .flat()
    .filter(Boolean);
  const playlists = (rails.playlists ?? []).filter(
    (playlist) => playlist.movies?.length,
  );

  return (
    <div className="jf-home pb-24 md:pb-12">
      <Marquee items={options} />
      <div className="relative z-10">
        <div className="intermission">
          <ResumeStrip items={rails.continue_watching} />
          <Link className="discovery" to="/explore">
            <small className="folio">{copy("Explorar", "Explore")}</small>
            <strong>{copy("Fora da rota", "Off the map")}</strong>
            <ArrowUpRight />
          </Link>
          <Link className="consult" to="/pulso">
            <small className="folio">Astra</small>
            <strong>{copy("Escolha por tempo", "Pick by time")}</strong>
            <svg
              viewBox="0 0 200 200"
              aria-hidden="true"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.1"
            >
              {Array.from({ length: 40 }, (_, i) => (
                <ellipse
                  key={i}
                  cx="100"
                  cy="136"
                  rx="88"
                  ry="40"
                  transform={`rotate(${i * 4.5} 100 100)`}
                />
              ))}
            </svg>
            <ArrowUpRight />
          </Link>
          <SurpriseButton />
        </div>
        <Link className="lf-strip" to="/cinema">
          <small className="jf-kicker">01 / {copy("Matinê", "Matinee")}</small>
          <strong>{copy("Depois da chuva.", "After the rain.")}</strong>
          <span>
            {copy("Montar minha sessão", "Plan my screening")}{" "}
            <ArrowUpRight size={18} />
          </span>
        </Link>

        <Portals libraries={libraries} film={films[1] || films[0]} />
        {channels.length > 0 && (
          <SpotlightRail
            title={copy("Entre mundos", "Across libraries")}
            items={mix}
            seeAllTo="/contents"
          />
        )}
        <SpotlightRail
          title={t("home.recentlyAdded")}
          items={rails.recently_added}
          seeAllTo="/movies"
        />
        <Moods />
        <Rail title={t("home.recommended")} items={rails.recommended} />

        {channels.map((l) => (
          <Rail
            key={l.hash}
            title={catalogCopy(l.name, i18n.language)}
            items={l.items}
            seeAllTo={`/content/${l.hash}`}
          />
        ))}
        {(data.extra_rails ?? []).map((rail) => {
          const to = rail.see_all ?? `/browse/${rail.id}`;
          if (rail.id.startsWith("collection:")) {
            return (
              <BillboardRail
                key={rail.id}
                title={rail.title.replace(/^Collection:\s*/i, "")}
                items={rail.items}
                seeAllTo={to}
                total={rail.total}
              />
            );
          }
          if (rail.id === "hidden_gems" || rail.id === "genre_roulette") {
            return (
              <SpotlightRail
                key={rail.id}
                title={catalogCopy(rail.title, i18n.language)}
                items={rail.items}
                seeAllTo={to}
                total={rail.total}
              />
            );
          }
          return (
            <Rail
              key={rail.id}
              title={catalogCopy(rail.title, i18n.language)}
              items={rail.items}
              seeAllTo={to}
              total={rail.total}
            />
          );
        })}

        {playlists.map((playlist) => (
          <BillboardRail
            key={playlist.hash}
            title={playlist.name}
            items={playlist.movies}
            seeAllTo={`/browse/collection:pl-${playlist.hash}`}
            total={playlist.movies.length}
          />
        ))}

        {/* Exploration closes the page after the catalog shelves. */}
        <div className="mb-12 mt-4 px-[3vw]">
          <div className="glass flex flex-col gap-6 rounded-card px-6 py-5 lg:flex-row lg:items-center lg:justify-between">
            {data.coverage ? <CoverageRing coverage={data.coverage} /> : null}
            <div className="min-w-0 flex-1 lg:px-6">
              <MoodChips />
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
