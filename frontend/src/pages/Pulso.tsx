import { isHiddenMode } from "../lib/hidden";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, AudioLines, RefreshCw } from "lucide-react";
import { Link, useSearchParams } from "react-router";
import { Iris, Trio, useCopy } from "../components/Lume";
import { ErrorState, RailSkeleton } from "../components/PageStates";
import { apiClient } from "../lib/api";
import type { HomeMovie } from "../lib/types";

type Picks = {
  items: HomeMovie[];
  intent?: {
    kind: string;
    language: string;
    audio: boolean;
    exclude: string[];
    captions: boolean;
    saved: boolean;
    sensitive: boolean;
  };
  more: boolean;
  mood: string;
  minutes: number;
  unseen: boolean;
};

function Soundwave() {
  return (
    <svg viewBox="0 0 900 280" aria-hidden="true" className="jf-wave">
      {Array.from({ length: 36 }, (_, i) => (
        <path
          key={i}
          fill="none"
          stroke="currentColor"
          strokeWidth=".9"
          opacity={0.22 + i / 62}
          d={`M0 155 C180 ${140 - i * 2} 200 ${270 + i * 2} 385 ${145 - i * 3} S540 ${25 + i * 8} 655 ${180 - i * 3} S830 ${70 + i * 6} 900 145`}
        />
      ))}
    </svg>
  );
}

export default function Pulso() {
  const copy = useCopy();
  const [params, set] = useSearchParams();
  const query = params.get("q") || "";
  const page = Number(params.get("page")) || 0;
  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["pulso", params.toString(), isHiddenMode()],
    queryFn: () =>
      apiClient.get<Picks>("/discovery/session/", {
        ...Object.fromEntries(params),
        clock: new Date().getHours() * 60 + new Date().getMinutes(),
      }),
  });
  const change = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (key !== "page") next.delete("page");
    if (["mood", "minutes", "unseen"].includes(key) && query) {
      next.delete("q");
      if (data?.minutes) next.set("minutes", String(data.minutes));
      if (data?.mood) next.set("mood", data.mood);
      if (data?.intent) {
        const i = data.intent;
        for (const [k, v] of Object.entries({
          kind: i.kind,
          language: i.language,
          audio: i.audio,
          exclude: i.exclude.join(","),
          subtitles: i.captions,
          saved: i.saved,
          sensitive: i.sensitive,
        }))
          if (v) next.set(k, String(v));
      }
      if (data?.unseen) next.set("unseen", "true");
    }
    if (key === "q") {
      next.delete("mood");
      next.delete("minutes");
    }
    if (value) next.set(key, value);
    else next.delete(key);
    set(next);
  };
  const moods = [
    ["", copy("Todo clima", "Any mood")],
    ["world", copy("Fantasia e ficção", "Fantasy & sci-fi")],
    ["road", copy("Aventura", "Adventure")],
    ["edge", copy("Suspense", "Thriller")],
    ["love", "Romance"],
    ["laugh", copy("Comédia", "Comedy")],
    ["action", copy("Ação", "Action")],
    ["fear", copy("Terror", "Horror")],
    ["family", copy("Família", "Family")],
    ["drama", "Drama"],
    ["docs", "Documentários"],
  ];
  const minutes = data?.minutes ?? Number(params.get("minutes"));
  return (
    <div className="jf-page jf-pulso">
      <section className="listening">
        <Soundwave />
        <Iris />
        <div className="jf-row">
          <div className="jf-kicker">
            <AudioLines size={18} /> Astra · Pulso
          </div>
          {!isHiddenMode() && (
            <button
              className="jf-astra"
              onClick={() => window.dispatchEvent(new Event("astra:open"))}
            >
              <AudioLines size={18} />
              {copy("Conversar", "Chat")}
            </button>
          )}
        </div>
        <h1 className="jf-display">
          {copy("Quanto tempo", "How much time")}
          <br />
          <em>{copy("você tem?", "do you have?")}</em>
        </h1>
        <form
          className="jf-prompt"
          onSubmit={(event) => {
            event.preventDefault();
            change(
              "q",
              String(
                new FormData(event.currentTarget).get("request") || "",
              ).trim(),
            );
          }}
        >
          <input
            key={query}
            defaultValue={query}
            aria-label={copy("Pedido para Astra", "Ask Astra")}
            maxLength={120}
            name="request"
            placeholder={copy(
              "Uma comédia de até 90 min que nunca vi",
              "An unseen comedy under 90 min",
            )}
          />
          <button aria-label={copy("Buscar", "Search")}>
            <ArrowRight size={21} />
          </button>
        </form>
      </section>
      <div className="jf-controls">
        <select
          aria-label={copy("Formato", "Format")}
          value={params.get("kind") || "movie"}
          onChange={(e) => change("kind", e.target.value)}
        >
          <option value="movie">{copy("Filmes", "Films")}</option>
          <option value="episode">{copy("Episódios", "Episodes")}</option>
        </select>
        {params.get("kind") !== "episode" && (
          <select
            aria-label={copy(
              "Idioma original ou faixa de áudio",
              "Original language or audio track",
            )}
            value={params.get("language") || ""}
            onChange={(e) => change("language", e.target.value)}
          >
            <option value="">{copy("Idioma", "Language")}</option>
            <option value="pt">Português</option>
            <option value="en">English</option>
            <option value="es">Español</option>
            <option value="ja">日本語</option>
            <option value="fr">Français</option>
            <option value="ko">한국어</option>
          </select>
        )}
        {[
          [30, "30 min"],
          [90, "1h30"],
          [120, "2h"],
          [0, copy("Sem pressa", "No limit")],
        ].map(([n, label]) => (
          <button
            key={n}
            aria-pressed={minutes === n}
            onClick={() => change("minutes", String(n))}
          >
            {label}
          </button>
        ))}
        <select
          aria-label={copy("Clima", "Mood")}
          value={data?.mood ?? params.get("mood") ?? ""}
          onChange={(e) => change("mood", e.target.value)}
        >
          {moods.map(([key, label]) => (
            <option value={key} key={key}>
              {label}
            </option>
          ))}
        </select>
        {[
          ["unseen", copy("Nunca vi", "Unseen")],
          ["rated", "★ 7+"],
          ["subtitles", copy("Com legenda", "Subtitled")],
        ].map(([key, label]) => {
          const active =
            key === "unseen"
              ? (data?.unseen ?? false)
              : params.get(key) === "true";
          return (
            <button
              key={key}
              aria-pressed={active}
              onClick={() => change(key, active ? "" : "true")}
            >
              {label}
            </button>
          );
        })}
      </div>
      {data?.intent && (
        <div className="lf-tools">
          {data.intent.kind === "episode" && (
            <span>{copy("Próximo episódio", "Next episode")}</span>
          )}
          {data.intent.language && (
            <span>
              {data.intent.audio
                ? copy("Áudio", "Audio")
                : copy("Idioma", "Language")}{" "}
              · {data.intent.language.toUpperCase()}
            </span>
          )}
          {data.intent.exclude.map((k) => (
            <span key={k}>− {moods.find((m) => m[0] === k)?.[1] || k}</span>
          ))}
          {data.intent.sensitive &&
            copy(
              "Não há alertas verificados de violência.",
              "No verified content warnings.",
            )}
          {data.intent.saved && copy("Minha lista", "Watchlist")}
          {data.intent.captions && copy("Com legendas", "With subtitles")}
          <Link className="jf-link" to="/cinema?view=diary">
            {copy("Preferências", "Preferences")} ↗
          </Link>
        </div>
      )}
      {isPending ? (
        <RailSkeleton />
      ) : isError ? (
        <ErrorState onRetry={refetch} />
      ) : !data.items.length ? (
        <div className="jf-row">
          <p>
            {copy("Nenhum título coube nessa seleção.", "No titles match.")}
          </p>
          <button className="jf-link" onClick={() => set({})}>
            {copy("Limpar filtros", "Clear filters")}
          </button>
        </div>
      ) : (
        <>
          <div className="jf-row">
            <h2>
              {moods.find(([key]) => key === data.mood && key)?.[1] ||
                copy("Para você", "For you")}
              {minutes ? ` · ${minutes} min` : ""}
            </h2>
            {(data.more || page > 0) && (
              <button
                className="jf-link"
                onClick={() => change("page", String(data.more ? page + 1 : 0))}
              >
                <RefreshCw size={16} />
                {copy("Trocar seleção", "New picks")}
              </button>
            )}
          </div>
          <Trio items={data.items} />
        </>
      )}
      <Link
        className="jf-link mt-8"
        to={`/search?q=${encodeURIComponent(query)}`}
      >
        {copy("Buscar no catálogo completo", "Search full catalog")}{" "}
        <ArrowRight size={17} />
      </Link>
    </div>
  );
}
