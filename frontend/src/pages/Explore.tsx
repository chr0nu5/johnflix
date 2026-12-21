import { Constellation } from "../components/Constellation";
import { useCopy } from "../components/Lume";
import { catalogCopy } from "../lib/catalogCopy";
import { Poster } from "../components/Poster";
import { useQuery } from "@tanstack/react-query";
import { Heart, Play, RotateCcw, Sparkles, X } from "lucide-react";
import {
  AnimatePresence,
  motion,
  useMotionValue,
  useTransform,
} from "motion/react";
import { useCallback, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useSearchParams } from "react-router";

import {
  EmptyState,
  ErrorState,
  Page,
  PageHeading,
} from "../components/PageStates";
import { apiClient } from "../lib/api";
import type { ExploreDeck, HomeMovie, SurprisePick } from "../lib/types";
import { playTarget, yearOf } from "../lib/utils";

const SWIPE_THRESHOLD = 120;
const REFILL_AT = 4;

/**
 * Explore: a real swipe deck. The top card drags with rotation — release
 * past the threshold to like (right, aurora glow) or skip (left). Keyboard
 * ←/→ and the buttons do the same. Every decision feeds /signals/ and every
 * shown card is recorded as an impression so the home rails stop repeating
 * what you have already seen here.
 */
export default function Explore() {
  const [params] = useSearchParams();
  if (params.get("view") === "deck") return <Deck />;
  return <Constellation />;
}

function Deck() {
  const copy = useCopy();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [deck, setDeck] = useState<HomeMovie[]>([]);
  const [gone, setGone] = useState(0);
  const dismissed = useRef(new Set<string>());
  const impressed = useRef(new Set<string>());
  const refilling = useRef(false);

  const { data, isPending, isError, refetch } = useQuery({
    queryKey: ["explore-deck"],
    queryFn: () =>
      apiClient.get<ExploreDeck>("/discovery/explore/", { limit: 20 }),
  });

  useEffect(() => {
    if (data?.deck) {
      setDeck((current) => {
        const known = new Set(current.map((item) => item.hash));
        return [
          ...current,
          ...data.deck.filter(
            (i) => !known.has(i.hash) && !dismissed.current.has(i.hash),
          ),
        ];
      });
    }
  }, [data]);

  /* Impressions: batch-register cards as they become visible at the top. */
  useEffect(() => {
    const visible = deck.slice(0, 1).map((item) => item.hash);
    const fresh = visible.filter((hash) => !impressed.current.has(hash));
    if (!fresh.length) return;
    fresh.forEach((hash) => impressed.current.add(hash));
    apiClient
      .post("/signals/impressions/", { hashes: fresh, surface: "explore" })
      .catch(() => {});
  }, [deck]);

  const refill = useCallback(async () => {
    if (refilling.current) return;
    refilling.current = true;
    try {
      const more = await apiClient.get<ExploreDeck>("/discovery/explore/", {
        limit: 20,
      });
      setDeck((current) => {
        const known = new Set(current.map((item) => item.hash));
        return [
          ...current,
          ...(more.deck ?? []).filter(
            (i) => !known.has(i.hash) && !dismissed.current.has(i.hash),
          ),
        ];
      });
    } catch {
      /* out of candidates is a valid end state */
    } finally {
      refilling.current = false;
    }
  }, []);

  const decide = useCallback(
    (type: "deck_like" | "deck_skip", item: HomeMovie) => {
      dismissed.current.add(item.hash);
      setDeck((current) => current.filter((entry) => entry.hash !== item.hash));
      setGone((count) => count + 1);
      apiClient
        .post("/signals/", { signals: [{ type, hash: item.hash, value: 1.0 }] })
        .catch(() => {});
      if (deck.length - 1 <= REFILL_AT) void refill();
    },
    [deck.length, refill],
  );

  /* Keyboard: ← skip, → like, Enter plays the top card. */
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || document.querySelector('[role="dialog"]'))
        return;
      const target = event.target as HTMLElement | null;
      if (
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable ||
          (event.key === "Enter" && target.closest("a,button")))
      ) {
        return;
      }
      const top = deck[0];
      if (!top) return;
      if (event.key === "ArrowLeft") decide("deck_skip", top);
      else if (event.key === "ArrowRight") decide("deck_like", top);
      else if (event.key === "Enter") navigate(playTarget(top));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [deck, decide, navigate]);

  const surprise = async () => {
    try {
      const pick = await apiClient.get<SurprisePick>("/discovery/surprise/");
      if (pick.pick) {
        apiClient
          .post("/signals/", {
            signals: [{ type: "surprise_accept", hash: pick.pick.hash }],
          })
          .catch(() => {});
        navigate(playTarget(pick.pick));
      }
    } catch {
      /* stay on the deck */
    }
  };

  return (
    <Page className="explore-table">
      <Link className="jf-link mb-4" to="/explore">
        {copy("Voltar à rede", "Back to network")}
      </Link>
      <PageHeading
        title={t("explore.title")}
        subtitle={t("explore.subtitle")}
      />

      {isPending && !deck.length ? (
        <div className="mx-auto mt-6 max-w-md">
          <div className="skeleton aspect-[2/3] w-full" />
        </div>
      ) : isError && !deck.length ? (
        <ErrorState onRetry={() => refetch()} />
      ) : !deck.length ? (
        <div className="mx-auto max-w-md text-center">
          <EmptyState message={t("explore.emptyDeck")} />
          {gone > 0 ? (
            <button
              type="button"
              onClick={() => void refill()}
              className="glass mx-auto mt-4 inline-flex items-center gap-2 rounded-pill px-5 py-2.5 text-sm font-medium transition hover:border-[var(--color-primary)]"
            >
              <RotateCcw size={15} aria-hidden="true" />
              {t("explore.reload")}
            </button>
          ) : null}
        </div>
      ) : (
        <div className="deck-layout mx-auto flex max-w-5xl flex-col items-center gap-8 lg:flex-row lg:items-start lg:justify-center lg:gap-16">
          {/* The deck */}
          <div className="deck-stack relative h-[min(66vh,620px)] w-[min(88vw,420px)] shrink-0">
            <AnimatePresence>
              {deck
                .slice(0, 3)
                .reverse()
                .map((item) => {
                  const index = deck.indexOf(item);
                  return (
                    <DeckCard
                      key={item.hash}
                      item={item}
                      index={index}
                      onDecide={decide}
                    />
                  );
                })}
            </AnimatePresence>
          </div>

          {/* Actions + hint */}
          <div className="deck-tools flex flex-row items-center gap-4 lg:mt-24 lg:flex-col lg:items-start lg:gap-6">
            <div className="flex items-center gap-4">
              <button
                type="button"
                onClick={() => deck[0] && decide("deck_skip", deck[0])}
                aria-label={t("explore.skip")}
                className="glass grid size-16 place-items-center rounded-full text-text-muted transition hover:scale-105 hover:border-danger hover:text-danger"
              >
                <X size={26} aria-hidden="true" />
              </button>
              <Link
                to={deck[0] ? playTarget(deck[0]) : "#"}
                aria-label={t("common.play")}
                className="bg-aurora grid size-20 place-items-center rounded-full text-white shadow-glow transition hover:scale-105"
              >
                <Play size={30} fill="currentColor" aria-hidden="true" />
              </Link>
              <button
                type="button"
                onClick={() => deck[0] && decide("deck_like", deck[0])}
                aria-label={t("explore.like")}
                className="glass grid size-16 place-items-center rounded-full text-text-muted transition hover:scale-105 hover:border-success hover:text-success"
              >
                <Heart size={26} aria-hidden="true" />
              </button>
            </div>

            <p className="hidden max-w-[240px] text-sm text-text-muted lg:block">
              {t("explore.keyboardHint")}
            </p>

            <button
              type="button"
              onClick={() => void surprise()}
              className="glass inline-flex items-center gap-2 rounded-pill px-5 py-2.5 text-sm font-semibold transition hover:border-[var(--color-primary)] hover:shadow-glow"
            >
              <Sparkles
                size={15}
                className="text-primary-hi"
                aria-hidden="true"
              />
              {t("home.surpriseMe")}
            </button>
          </div>
        </div>
      )}
    </Page>
  );
}

function DeckCard({
  item,
  index,
  onDecide,
}: {
  item: HomeMovie;
  index: number;
  onDecide: (type: "deck_like" | "deck_skip", item: HomeMovie) => void;
}) {
  const { i18n } = useTranslation();
  const x = useMotionValue(0);
  const rotate = useTransform(x, [-260, 260], [-11, 11]);
  const likeOpacity = useTransform(x, [40, SWIPE_THRESHOLD], [0, 1]);
  const skipOpacity = useTransform(x, [-SWIPE_THRESHOLD, -40], [1, 0]);
  const isTop = index === 0;
  const year = yearOf(item.date);

  return (
    <motion.div
      className="absolute inset-0"
      style={{ x, rotate, zIndex: 10 - index }}
      initial={{ scale: 0.94, y: 22, opacity: 0 }}
      animate={{
        scale: 1 - index * 0.045,
        y: index * 14,
        opacity: index > 2 ? 0 : 1,
      }}
      exit={{
        x: x.get() >= 0 ? 480 : -480,
        opacity: 0,
        transition: { duration: 0.28 },
      }}
      transition={{ type: "spring", stiffness: 260, damping: 26 }}
      drag={isTop ? "x" : false}
      dragConstraints={{ left: 0, right: 0 }}
      dragElastic={0.72}
      onDragEnd={(_, info) => {
        if (info.offset.x > SWIPE_THRESHOLD) onDecide("deck_like", item);
        else if (info.offset.x < -SWIPE_THRESHOLD) onDecide("deck_skip", item);
      }}
    >
      <div className="tile h-full w-full select-none">
        <Poster item={item} caption={false} eager={isTop} />
        {/* Card scrim + meta */}
        <div
          className="absolute inset-x-0 bottom-0 px-6 pb-6 pt-24"
          style={{
            background:
              "linear-gradient(to top, rgb(0 0 0 / 0.86), transparent)",
          }}
        >
          {item.deck_reason ? (
            <span className="glass mb-2 inline-block rounded-pill px-3 py-1 text-xs font-medium text-primary-hi">
              {catalogCopy(item.deck_reason, i18n.language)}
            </span>
          ) : null}
          <h3 className="font-display text-2xl font-bold leading-tight">
            {item.title}
          </h3>
          <p className="mt-1 flex items-center gap-2 text-sm text-text-muted">
            {year ? <span>{year}</span> : null}
            {typeof item.tmdb_rating === "number" && item.tmdb_rating > 0 ? (
              <span>
                <span className="text-primary-hi">★</span>{" "}
                {item.tmdb_rating.toFixed(1)}
              </span>
            ) : null}
            {item.duration ? (
              <span>{Math.round(item.duration / 60)} min</span>
            ) : null}
          </p>
        </div>

        {/* Like / skip stamps while dragging */}
        {isTop ? (
          <>
            <motion.div
              className="absolute left-5 top-5 rounded-xl border-2 px-4 py-1.5 font-display text-xl font-bold"
              style={{
                opacity: likeOpacity,
                borderColor: "var(--color-success)",
                color: "var(--color-success)",
                rotate: -12,
                boxShadow: "0 0 30px rgb(52 211 153 / 0.4)",
              }}
            >
              LIKE
            </motion.div>
            <motion.div
              className="absolute right-5 top-5 rounded-xl border-2 px-4 py-1.5 font-display text-xl font-bold"
              style={{
                opacity: skipOpacity,
                borderColor: "var(--color-danger)",
                color: "var(--color-danger)",
                rotate: 12,
                boxShadow: "0 0 30px rgb(244 84 124 / 0.4)",
              }}
            >
              SKIP
            </motion.div>
          </>
        ) : null}
      </div>
    </motion.div>
  );
}
