import { Info, Play } from "lucide-react";
import {
  duration,
  Art,
  Sequence,
  Title,
  useCopy,
  useCatalogLabel,
} from "./Lume";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Clip } from "./Clip";
import { PlaylistQuickAdd } from "./PlaylistQuickAdd";
import { WatchlistButton } from "./WatchlistButton";
import type { HomeMovie } from "../lib/types";
import { playTarget, yearOf } from "../lib/utils";

function itemKindLink(item: HomeMovie) {
  if (item.type === "media") return `/media/${item.hash}`;
  return item.type === "episode" ? playTarget(item) : `/filme/${item.hash}`;
}
function FeaturedFilm({
  item,
  children,
  label,
}: {
  item: HomeMovie;
  children: React.ReactNode;
  label?: string;
}) {
  const copy = useCopy();
  const translate = useCatalogLabel();
  const { t } = useTranslation();
  const year = yearOf(item.date);

  const detail = itemKindLink(item);
  const backdrop = item.backdrop || item.cover;
  const itemKind =
    item.type === "media"
      ? "media"
      : item.type === "episode"
        ? "episode"
        : "movie";

  return (
    <section className="premiere" aria-label={copy("Destaques", "Spotlight")}>
      <div
        key={item.hash}
        className="photogram"
        onPointerMove={(e) => {
          if (e.pointerType !== "mouse") return;
          const rect = e.currentTarget.getBoundingClientRect();
          e.currentTarget.style.setProperty(
            "--offset",
            `${(0.5 - (e.clientX - rect.x) / rect.width) * 2}%`,
          );
        }}
      >
        <Link to={detail} aria-label={item.title} tabIndex={-1}>
          {backdrop ? (
            <img
              src={backdrop}
              fetchPriority="high"
              onError={(event) => {
                if (!event.currentTarget.src.endsWith("/lume/lume.webp"))
                  event.currentTarget.src = "/lume/lume.webp";
              }}
              alt=""
              className="absolute inset-0 h-full w-full object-cover"
            />
          ) : null}
        </Link>
        <Clip item={item} />
      </div>
      <div key={`program-${item.hash}`} className="program" aria-live="polite">
        <div className="edition folio">
          <svg viewBox="0 0 44 44" aria-hidden="true">
            {Array.from({ length: 24 }, (_, i) => (
              <path
                key={i}
                transform={`rotate(${i * 15} 22 22)`}
                d="M22 1v14"
                stroke="currentColor"
                strokeWidth={i % 2 ? 1.4 : 2}
              />
            ))}
          </svg>
          {translate(label || item.library || copy("Em cartaz", "Now showing"))}
        </div>
        <h1
          className={
            item.title.length > 40
              ? "epic"
              : item.title.length > 23
                ? "long"
                : item.title.length > 12
                  ? "medium"
                  : ""
          }
        >
          <Link to={detail}>
            <Title title={item.title} />
          </Link>
        </h1>
        <div className="jf-meta">
          {[
            year,
            translate(item.genre?.[0]?.name || ""),
            duration(item.duration),
            item.tmdb_rating ? "★ " + item.tmdb_rating.toFixed(1) : "",
          ]
            .filter(Boolean)
            .map((value, i) => (
              <span key={i}>{value}</span>
            ))}
        </div>
        {(item.tagline || item.description) && (
          <p>{item.tagline || item.description}</p>
        )}
        <div className="jf-actions">
          <Link to={playTarget(item)} className="jf-play">
            <Play size={18} fill="currentColor" />
            {itemKind === "media" &&
            !item.preview_episode &&
            !item.first_episode_hash
              ? copy("Ver episódios", "Episodes")
              : t("common.play")}
          </Link>
          <WatchlistButton
            hash={item.hash}
            kind={itemKind}
            initial={item.is_watchlist}
            size={19}
          />
          {itemKind !== "episode" && (
            <Link
              className="jf-round"
              aria-label={copy("Ver ficha", "Details")}
              to={detail}
            >
              <Info size={19} />
            </Link>
          )}
          {itemKind !== "episode" && (
            <PlaylistQuickAdd itemHash={item.hash} kind={itemKind} />
          )}
        </div>
      </div>
      {children}
    </section>
  );
}

export function Marquee({
  items,
  label,
}: {
  items: HomeMovie[];
  label?: string;
}) {
  const [selected, move] = useState(0);
  const options = items
    .filter(
      (item, i) => item && items.findIndex((a) => a.hash === item.hash) === i,
    )
    .slice(0, 5);
  const index = selected < options.length ? selected : 0;
  const heroItem = options[index];
  if (!heroItem) return null;
  return (
    <FeaturedFilm key={heroItem.hash} label={label} item={heroItem}>
      {options.length > 1 && (
        <div className="contact-sheet">
          <div className="negatives">
            {options.map((film, i) => (
              <button
                key={film.hash}
                onClick={() => move(i)}
                title={film.title}
                aria-label={film.title}
                aria-pressed={i === index}
              >
                <Art item={film} />
              </button>
            ))}
          </div>
          <Sequence index={index} total={options.length} move={move} />
        </div>
      )}
    </FeaturedFilm>
  );
}
