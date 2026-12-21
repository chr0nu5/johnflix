import { catalogCopy } from "../lib/catalogCopy";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "../lib/api";
import { isHiddenMode } from "../lib/hidden";
import {
  ArrowRight,
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Play,
} from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import type { DynamicCollection, HomeMovie } from "../lib/types";
import { playTarget, yearOf } from "../lib/utils";
import { WatchlistButton } from "./WatchlistButton";

export function useCopy() {
  const { i18n } = useTranslation();
  return (pt: string, en: string) => (i18n.language.startsWith("pt") ? pt : en);
}

export function useCatalogLabel() {
  const { i18n } = useTranslation();
  return (name: string) => catalogCopy(name, i18n.language);
}

export function Title({ title }: { title: string }) {
  const parts = title.trim().split(" ");
  const last = parts.pop();
  return (
    <>
      {parts.join(" ")} <em>{last}</em>
    </>
  );
}

export function duration(seconds?: number) {
  if (!seconds) return "";
  const m = Math.ceil(seconds / 60);
  return m < 60
    ? `${m} min`
    : `${Math.floor(m / 60)}h ${m % 60 || ""}${m % 60 ? "min" : ""}`;
}

export function Art({
  item,
  eager = false,
}: {
  item: HomeMovie;
  eager?: boolean;
}) {
  const [failed, setFailed] = useState(false);
  const url = item.backdrop || item.cover;
  return (
    <img
      alt=""
      src={!failed && url ? url : "/lume/lume.webp"}
      loading={eager ? "eager" : "lazy"}
      onError={() => setFailed(true)}
    />
  );
}

export function Sequence({
  index,
  total,
  move,
}: {
  index: number;
  total: number;
  move: (index: number) => void;
}) {
  const copy = useCopy();
  if (total < 2) return null;
  return (
    <div className="jf-sequence">
      <span aria-live="polite">
        <strong>{String(index + 1).padStart(2, "0")}</strong> /{" "}
        {String(total).padStart(2, "0")}
      </span>
      <button
        aria-label={copy("Anterior", "Previous")}
        onClick={() => move((index + total - 1) % total)}
      >
        <ChevronLeft size={19} />
      </button>
      <button
        aria-label={copy("Próximo", "Next")}
        onClick={() => move((index + 1) % total)}
      >
        <ChevronRight size={19} />
      </button>
    </div>
  );
}

export function Moods() {
  const copy = useCopy();
  const moods = [
    ["world", copy("Outro mundo", "Other worlds")],
    ["love", copy("Um romance", "Falling in love")],
    ["road", copy("Na estrada", "On the road")],
    ["edge", copy("Sob tensão", "On edge")],
  ];
  return (
    <section className="jf-moods">
      <div className="jf-row">
        <h2>{copy("Qual é o clima de hoje?", "What's the mood?")}</h2>
        <Link to="/pulso">
          {copy("Escolher por tempo", "Pick by time")} <ArrowRight size={17} />
        </Link>
      </div>
      <div className="jf-grid">
        {moods.map(([key, label], i) => (
          <Link to={`/pulso?mood=${key}`} key={key}>
            <i
              style={{
                backgroundPosition: `${i % 2 ? "right" : "left"} ${i < 2 ? "top" : "center"}`,
              }}
            />
            <span>{label}</span>
            <ArrowUpRight size={21} />
          </Link>
        ))}
      </div>
    </section>
  );
}

export function Trio({
  items,
  numbered = false,
}: {
  items: HomeMovie[];
  numbered?: boolean;
}) {
  const copy = useCopy();
  return (
    <div className={`jf-trio ${numbered ? "jf-numbered" : ""}`}>
      {items.map((item, i) => (
        <article key={item.hash}>
          <Link
            to={
              item.type === "episode" ? playTarget(item) : `/filme/${item.hash}`
            }
          >
            <div className="jf-still">
              <Art item={item} />
              {numbered && <i>0{i + 1}</i>}
            </div>
            <h3>{item.title}</h3>
            <p>
              {[
                yearOf(item.date),
                duration(item.duration),
                item.tmdb_rating ? "★ " + item.tmdb_rating.toFixed(1) : "",
              ]
                .filter(Boolean)
                .join("  ·  ")}
            </p>
          </Link>
          <div className="jf-tools">
            <Link
              className="glass"
              to={playTarget(item)}
              aria-label={copy("Assistir", "Play") + " " + item.title}
            >
              <Play size={15} fill="currentColor" />
            </Link>
            <WatchlistButton
              kind={item.type === "episode" ? "episode" : "movie"}
              initial={item.is_watchlist}
              hash={item.hash}
            />
          </div>
        </article>
      ))}
    </div>
  );
}

function SaveSelection({ items }: { items: HomeMovie[] }) {
  const cache = useQueryClient();
  const copy = useCopy();
  const save = useMutation({
    mutationFn: () =>
      apiClient.post<{ added: number }>("/discovery/save-selection/", {
        hidden: isHiddenMode(),
        hashes: items.map((m) => m.hash),
      }),
    onSuccess: () => {
      void cache.invalidateQueries();
    },
  });
  return (
    <button
      type="button"
      className="jf-link"
      disabled={save.isPending || save.isSuccess}
      onClick={() => save.mutate()}
    >
      {save.isSuccess
        ? copy("Seleção salva", "Saved")
        : save.isError
          ? copy("Tentar novamente", "Retry")
          : copy(
              `+ Salvar ${items.length} na minha lista`,
              `+ Save ${items.length} to my list`,
            )}
    </button>
  );
}

export function Exhibition({
  collections,
}: {
  collections: DynamicCollection[];
}) {
  const [index, setIndex] = useState(0);
  const copy = useCopy();
  const picks = collections.filter((c) => c.items.length >= 3);
  const current = picks[index] ?? picks[0];
  if (!current) return null;
  return (
    <section className="jf-exhibition">
      <div className="jf-row">
        <span className="jf-kicker">
          {copy("Matinê  /  Mostras", "Matinée  /  Collections")}
        </span>
        <Sequence index={index} total={picks.length} move={setIndex} />
      </div>
      <h1 key={current.id} className="jf-display">
        <Title title={current.title.replace(/^Collection:\s*/i, "")} />
      </h1>
      <Trio items={current.items.slice(0, 3)} numbered />
      <div className="jf-row mt-8">
        <Link
          className="jf-link"
          to={current.see_all ?? `/browse/${current.id}`}
        >
          {copy("Ver a mostra completa", "Full collection")}{" "}
          <ArrowRight size={18} />
        </Link>
        <SaveSelection key={current.id} items={current.items} />
      </div>
    </section>
  );
}

/** Rotating aperture shared by the masthead, Astra and the loading state. */
export function Iris() {
  return (
    <svg
      className="iris"
      viewBox="0 0 64 64"
      aria-hidden="true"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.8"
    >
      {Array.from({ length: 24 }, (_, i) => (
        <path
          key={i}
          transform={`rotate(${i * 15} 32 32)`}
          d="M32 2Q43 14 36 23"
        />
      ))}
    </svg>
  );
}
