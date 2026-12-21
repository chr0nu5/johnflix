import { useCopy } from "./Lume";
import { Dialog } from "radix-ui";
import { AnimatePresence, motion } from "motion/react";
import {
  X,
  ArrowUpRight,
  Clapperboard,
  Film,
  Layers,
  Search,
  Tag as TagIcon,
  Tv,
  Users,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { apiClient } from "../lib/api";
import type { SearchSuggestion } from "../lib/types";

const DEBOUNCE_MS = 120;

const ICONS = {
  movie: Film,
  episode: Clapperboard,
  media: Tv,
  content: Layers,
  genre: Layers,
  tag: TagIcon,
} as const;

const FALLBACK_ICON = Users;

/** Groups keep their catalogue order so results never jump around. */
const GROUP_ORDER: SearchSuggestion["type"][] = [
  "movie",
  "episode",
  "media",
  "content",
  "genre",
  "tag",
];

export function CommandPalette() {
  const { t } = useTranslation();
  const copy = useCopy();
  const navigate = useNavigate();

  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [suggestions, setSuggestions] = useState<SearchSuggestion[]>([]);
  const [loading, setLoading] = useState(false);
  const [cursor, setCursor] = useState(0);

  const inputRef = useRef<HTMLInputElement>(null);
  const requestId = useRef(0);

  /* Global triggers: ⌘K / Ctrl+K, plus the header's custom event. */
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      const typing =
        target &&
        (target.tagName === "INPUT" ||
          target.tagName === "TEXTAREA" ||
          target.isContentEditable);

      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setOpen((prev) => !prev);
        return;
      }
      if (event.key === "Escape" && open && !typing) {
        setOpen(false);
      }
    };
    const onOpenRequest = () => setOpen(true);

    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("nova:open-palette", onOpenRequest);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("nova:open-palette", onOpenRequest);
    };
  }, [open]);

  useEffect(() => {
    if (open) {
      const handle = window.setTimeout(() => inputRef.current?.focus(), 60);
      return () => window.clearTimeout(handle);
    } else {
      setQuery("");
      setSuggestions([]);
      setCursor(0);
    }
  }, [open]);

  /* Debounced suggestions; stale responses are discarded by request id. */
  useEffect(() => {
    if (!open) return;
    const term = query.trim();
    if (term.length < 2) {
      setSuggestions([]);
      setLoading(false);
      return;
    }

    const id = ++requestId.current;
    setSuggestions([]);
    setCursor(0);
    setLoading(true);
    const handle = window.setTimeout(() => {
      apiClient
        .get<{ suggestions: SearchSuggestion[] }>("/search/suggest/", {
          q: term,
        })
        .then((data) => {
          if (id !== requestId.current) return;
          setSuggestions(data.suggestions ?? []);
          setCursor(0);
        })
        .catch(() => {
          if (id !== requestId.current) return;
          setSuggestions([]);
        })
        .finally(() => {
          if (id === requestId.current) setLoading(false);
        });
    }, DEBOUNCE_MS);

    return () => {
      window.clearTimeout(handle);
      requestId.current++;
    };
  }, [query, open]);

  const grouped = useMemo(() => {
    const buckets = new Map<SearchSuggestion["type"], SearchSuggestion[]>();
    for (const item of suggestions) {
      const list = buckets.get(item.type) ?? [];
      list.push(item);
      buckets.set(item.type, list);
    }
    return GROUP_ORDER.filter((type) => buckets.has(type)).map((type) => ({
      type,
      items: buckets.get(type) as SearchSuggestion[],
    }));
  }, [suggestions]);

  /* Flat order drives keyboard selection across groups. */
  const flat = useMemo(
    () => grouped.flatMap((group) => group.items),
    [grouped],
  );

  useEffect(() => {
    if (open && flat.length)
      document
        .getElementById(`choice-${cursor}`)
        ?.scrollIntoView({ block: "nearest" });
  }, [cursor, flat, open]);
  const go = useCallback(
    (item: SearchSuggestion | undefined) => {
      if (!item) return;
      setOpen(false);
      navigate(item.url);
    },
    [navigate],
  );

  const onInputKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setCursor((prev) => (flat.length ? (prev + 1) % flat.length : 0));
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setCursor((prev) =>
        flat.length ? (prev - 1 + flat.length) % flat.length : 0,
      );
    } else if (event.key === "Enter") {
      event.preventDefault();
      if (flat.length) {
        go(flat[cursor]);
      } else if (query.trim()) {
        setOpen(false);
        navigate(`/search?search=${encodeURIComponent(query.trim())}`);
      }
    } else if (event.key === "Escape") {
      event.preventDefault();
      setOpen(false);
    }
  };

  return (
    <AnimatePresence>
      {open && (
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Portal>
            <motion.div
              className="finder fixed inset-0 z-[70] flex items-start justify-center p-4 pt-[12vh]"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              exit={{ opacity: 0 }}
            >
              <Dialog.Overlay className="absolute inset-0" />
              <Dialog.Content asChild aria-describedby={undefined}>
                <motion.div
                  role="dialog"
                  aria-modal="true"
                  aria-label={t("palette.title")}
                  initial={{ opacity: 0, y: -12, scale: 0.98 }}
                  animate={{ opacity: 1, y: 0, scale: 1 }}
                  exit={{ opacity: 0, y: -12, scale: 0.98 }}
                  transition={{ duration: 0.18, ease: [0.22, 1, 0.36, 1] }}
                  className="finder-page relative w-full"
                  style={{ borderColor: "var(--color-border)" }}
                >
                  <div className="finder-top">
                    <Dialog.Title className="folio">
                      {t("palette.title")}
                    </Dialog.Title>
                    <Dialog.Close aria-label={t("common.close")}>
                      <kbd>ESC</kbd>
                      <X size={20} />
                    </Dialog.Close>
                  </div>
                  <div
                    className="finder-field flex items-center gap-3 border-b px-4 py-3"
                    style={{ borderColor: "var(--color-border)" }}
                  >
                    <Search
                      size={18}
                      className="text-[var(--color-text-muted)]"
                    />
                    <input
                      ref={inputRef}
                      value={query}
                      onChange={(event) => setQuery(event.target.value)}
                      onKeyDown={onInputKeyDown}
                      placeholder={t("palette.placeholder")}
                      aria-label={t("palette.placeholder")}
                      className="flex-1 bg-transparent text-base outline-none placeholder:text-[var(--color-text-muted)]"
                    />
                    <button
                      aria-label={t("palette.seeAll")}
                      onClick={() => {
                        setOpen(false);
                        navigate(
                          `/search?search=${encodeURIComponent(query.trim())}`,
                        );
                      }}
                    >
                      <ArrowUpRight />
                    </button>
                  </div>

                  <div className="finder-results overflow-y-auto py-2">
                    {loading && !flat.length && (
                      <p className="px-4 py-6 text-center text-sm text-[var(--color-text-muted)]">
                        {t("palette.searching")}
                      </p>
                    )}

                    {!loading && query.trim().length >= 2 && !flat.length && (
                      <p className="px-4 py-6 text-center text-sm text-[var(--color-text-muted)]">
                        {t("palette.empty", { query: query.trim() })}
                      </p>
                    )}

                    {query.trim().length < 2 && (
                      <p className="px-4 py-6 text-center text-sm text-[var(--color-text-muted)]">
                        {t("palette.hint")}
                      </p>
                    )}

                    {query.trim().length < 2 && (
                      <nav className="finder-links">
                        {[
                          [
                            "/search",
                            copy("Busca com filtros", "Advanced search"),
                          ],
                          ["/genres", t("nav.genres")],
                          ["/tags", t("nav.tags")],
                          ["/pulso", "Astra"],
                        ].map(([path, label]) => (
                          <button
                            key={path}
                            onClick={() => {
                              setOpen(false);
                              navigate(path);
                            }}
                          >
                            {label}
                            <ArrowUpRight size={18} />
                          </button>
                        ))}
                      </nav>
                    )}
                    {grouped.map((group) => (
                      <div key={group.type} className="mb-1">
                        <p className="px-4 py-1 text-[11px] uppercase tracking-wide text-[var(--color-text-muted)]">
                          {t(`palette.groups.${group.type}`)}
                        </p>
                        <ul>
                          {group.items.map((item) => {
                            const index = flat.indexOf(item);
                            const Icon = ICONS[item.type] ?? FALLBACK_ICON;
                            const active = index === cursor;
                            return (
                              <li key={`${item.type}-${item.hash}`}>
                                <button
                                  type="button"
                                  id={`choice-${index}`}
                                  onMouseEnter={() => setCursor(index)}
                                  onClick={() => go(item)}
                                  className={[
                                    "flex w-full items-center gap-3 px-4 py-2 text-left text-sm",
                                    active ? "bg-white/10" : "hover:bg-white/5",
                                  ].join(" ")}
                                >
                                  {item.cover ? (
                                    <img
                                      alt=""
                                      src={item.cover}
                                      loading="lazy"
                                    />
                                  ) : (
                                    <Icon
                                      size={16}
                                      className="shrink-0 text-[var(--color-primary-hi)]"
                                    />
                                  )}
                                  <span className="truncate">{item.title}</span>
                                  {item.subtitle && (
                                    <span className="ml-auto truncate text-xs text-[var(--color-text-muted)]">
                                      {item.subtitle}
                                    </span>
                                  )}
                                </button>
                              </li>
                            );
                          })}
                        </ul>
                      </div>
                    ))}
                  </div>

                  {!!flat.length && (
                    <div
                      className="flex items-center justify-between border-t px-4 py-2 text-[11px] text-[var(--color-text-muted)]"
                      style={{ borderColor: "var(--color-border)" }}
                    >
                      <span>{t("palette.navigateHint")}</span>
                      <button
                        type="button"
                        className="underline hover:text-[var(--color-text)]"
                        onClick={() => {
                          setOpen(false);
                          navigate(
                            `/search?search=${encodeURIComponent(query.trim())}`,
                          );
                        }}
                      >
                        {t("palette.seeAll")}
                      </button>
                    </div>
                  )}
                </motion.div>
              </Dialog.Content>
            </motion.div>
          </Dialog.Portal>
        </Dialog.Root>
      )}
    </AnimatePresence>
  );
}
