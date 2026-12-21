import { Iris } from "./Lume";
import { ArrowUpRight } from "lucide-react";
import { localAstra, type LocalAnswer } from "../lib/localAstra";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

import {
  AgentError,
  ChatDone,
  fetchConversation,
  fetchConversations,
  streamChat,
} from "../lib/agent";
import { apiClient } from "../lib/api";
import { useSiteConfig } from "../lib/config";
import { isHiddenMode, isSuperuser } from "../lib/hidden";
import type { UserProfile } from "../lib/types";

/* localStorage keys — exact legacy contract. */
const CONVERSATION_KEY = "astra_conversation_id";
const MESSAGES_KEY = "astra_messages";
const SCROLL_LOCK_CLASS = "astra-no-scroll";
const NAVIGATION_TIMEOUT_MS = 15000;
const AI_SUBTITLE_RE = /\[ENABLE_AI_SUBTITLES(?::([a-z]{2}))?\]/i;
const DEFAULT_SUBTITLE_LANGUAGE = "pt";

interface ChatMessage extends LocalAnswer {
  id: string;
  role: "user" | "assistant";
  content: string;
  streaming?: boolean;
}

const QUICK_ACTIONS = [
  { key: "surprise", icon: "✨" },
  { key: "missing", icon: "🔍" },
  { key: "mood", icon: "🎭" },
  { key: "continue", icon: "▶️" },
] as const;

/** Friendly label for the tool the agent is currently running. */
const TOOL_LABEL_KEYS: Record<string, string> = {
  advanced_search: "agent.tools.searching",
  fuzzy_search_catalog: "agent.tools.searching",
  fuzzy_search_movies: "agent.tools.searching",
  search_shows: "agent.tools.searching",
  search_series: "agent.tools.searching",
  search_genres: "agent.tools.browsingGenres",
  search_tags: "agent.tools.browsingCast",
  find_by_person: "agent.tools.browsingCast",
  surprise_me: "agent.tools.picking",
  get_hidden_gems: "agent.tools.digging",
  get_coverage_stats: "agent.tools.stats",
  get_explore_deck: "agent.tools.exploring",
  get_watch_stats: "agent.tools.stats",
  get_series_progress: "agent.tools.series",
  create_playlist: "agent.tools.playlist",
  smart_watchlist: "agent.tools.watchlist",
  mood_recommendation: "agent.tools.mood",
  compare_movies: "agent.tools.comparing",
  navigate_to: "agent.tools.navigating",
};

const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;

export function AstraAgent() {
  const { t, i18n } = useTranslation();
  const pt = i18n.language.startsWith("pt");
  const { config } = useSiteConfig();
  const navigate = useNavigate();
  const location = useLocation();

  const [open, setOpen] = useState(false);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [input, setInput] = useState("");
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [activeTool, setActiveTool] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [pendingNav, setPendingNav] = useState<string | null>(null);
  const [navProgress, setNavProgress] = useState(0);

  const abortRef = useRef<(() => void) | null>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const navTimerRef = useRef<number | null>(null);

  const agentName = config.agent.name || "Astra";
  const authenticated = apiClient.isAuthenticated();
  const superuser = isSuperuser();
  /* The panel is hidden in restricted mode: the agent has no notion of it. */
  const remote = config.agent.enabled;
  const visible = authenticated && !isHiddenMode();
  useEffect(() => {
    if (!visible) return;
    const launch = () => setOpen(true);
    window.addEventListener("astra:open", launch);
    return () => window.removeEventListener("astra:open", launch);
  }, [visible]);
  const isPlayer = location.pathname.startsWith("/player/");

  /* ---------------------------------------------------------------- history */

  useEffect(() => {
    if (!visible || !remote) return;
    let cancelled = false;

    const restore = async () => {
      try {
        const conversations = await fetchConversations();
        if (cancelled || !conversations.length) throw new Error("empty");
        const latest = conversations[0];
        const history = await fetchConversation(latest.conversation_id);
        if (cancelled) return;
        setConversationId(latest.conversation_id);
        setMessages(
          history
            .filter((m) => m.role !== "system")
            .map((m) => ({
              id: newId(),
              role: m.role as "user" | "assistant",
              content: m.content,
            })),
        );
      } catch {
        if (cancelled) return;
        /* Offline / first run: fall back to the local mirror. */
        try {
          const storedId = localStorage.getItem(CONVERSATION_KEY);
          const storedMessages = localStorage.getItem(MESSAGES_KEY);
          if (storedId) setConversationId(storedId);
          if (storedMessages) {
            const parsed = JSON.parse(storedMessages) as ChatMessage[];
            if (Array.isArray(parsed)) setMessages(parsed);
          }
        } catch {
          /* ignore corrupt local state */
        }
      }
    };

    void restore();
    return () => {
      cancelled = true;
    };
  }, [visible, remote]);

  useEffect(() => {
    if (!visible || !open) return;
    apiClient
      .get<UserProfile>("/profile/", { _skipHiddenParam: true })
      .then(setProfile)
      .catch(() => setProfile(null));
  }, [visible, open]);

  /* Mirror the last 20 messages locally so a reload keeps the thread. */
  useEffect(() => {
    if (!messages.length || !remote) return;
    try {
      localStorage.setItem(MESSAGES_KEY, JSON.stringify(messages.slice(-20)));
      if (conversationId) {
        localStorage.setItem(CONVERSATION_KEY, conversationId);
      }
    } catch {
      /* quota — non-fatal */
    }
  }, [messages, conversationId, remote]);

  /* ------------------------------------------------------------ scroll lock */

  useEffect(() => {
    const root = document.documentElement;
    const body = document.body;
    if (open) {
      root.classList.add(SCROLL_LOCK_CLASS);
      body.classList.add(SCROLL_LOCK_CLASS);
      window.setTimeout(() => inputRef.current?.focus(), 120);
    } else {
      root.classList.remove(SCROLL_LOCK_CLASS);
      body.classList.remove(SCROLL_LOCK_CLASS);
    }
    return () => {
      root.classList.remove(SCROLL_LOCK_CLASS);
      body.classList.remove(SCROLL_LOCK_CLASS);
    };
  }, [open]);

  useEffect(() => {
    scrollRef.current?.scrollTo({
      top: scrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [messages, activeTool]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape" && open) setOpen(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  /* ------------------------------------------------------------- navigation */

  const cancelNavigation = useCallback(() => {
    if (navTimerRef.current) {
      window.clearInterval(navTimerRef.current);
      navTimerRef.current = null;
    }
    setPendingNav(null);
    setNavProgress(0);
  }, []);

  useEffect(() => {
    if (!pendingNav) return;
    const started = Date.now();
    navTimerRef.current = window.setInterval(() => {
      const elapsed = Date.now() - started;
      const pct = Math.min(100, (elapsed / NAVIGATION_TIMEOUT_MS) * 100);
      setNavProgress(pct);
      if (elapsed >= NAVIGATION_TIMEOUT_MS) {
        const target = pendingNav;
        cancelNavigation();
        setOpen(false);
        /* Router navigation, not a full reload. */
        navigate(target);
      }
    }, 100);
    return () => {
      if (navTimerRef.current) window.clearInterval(navTimerRef.current);
    };
  }, [pendingNav, cancelNavigation, navigate]);

  const navigationLabel = useMemo(() => {
    if (!pendingNav) return "";
    if (pendingNav.startsWith("/player/")) return t("agent.nav.player");
    if (
      pendingNav.startsWith("/my-playlists") ||
      pendingNav.includes("playlist")
    ) {
      return t("agent.nav.playlist");
    }
    if (
      pendingNav.startsWith("/media/") ||
      pendingNav.startsWith("/content/")
    ) {
      return t("agent.nav.details");
    }
    return t("agent.nav.generic");
  }, [pendingNav, t]);

  /* --------------------------------------------------------- AI subtitles */

  const handleSubtitleMarker = useCallback(
    (text: string): string => {
      const match = text.match(AI_SUBTITLE_RE);
      if (!match) return text;

      const language = (match[1] || DEFAULT_SUBTITLE_LANGUAGE).toLowerCase();
      const cleaned = text.replace(AI_SUBTITLE_RE, "").trim();

      if (superuser) {
        window.dispatchEvent(
          new CustomEvent("astra:enable-ai-subtitles", {
            detail: { language },
          }),
        );
        window.setTimeout(() => setOpen(false), 5000);
        return cleaned || t("agent.subtitles.enabled", { language });
      }
      return cleaned
        ? `${cleaned}\n\n${t("agent.subtitles.restricted")}`
        : t("agent.subtitles.restricted");
    },
    [superuser, t],
  );

  /* -------------------------------------------------------------- sending */

  const send = useCallback(
    (raw: string) => {
      const text = raw.trim();
      if (!text || busy) return;

      setError(null);
      setInput("");
      cancelNavigation();

      const userMessage: ChatMessage = {
        id: newId(),
        role: "user",
        content: text,
      };
      const assistantId = newId();
      setMessages((prev) => [
        ...prev,
        userMessage,
        { id: assistantId, role: "assistant", content: "", streaming: true },
      ]);
      setBusy(true);

      function localReply() {
        void localAstra(text, isPlayer, pt)
          .then((answer) => {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId
                  ? { ...m, ...answer, streaming: false }
                  : m,
              ),
            );
          })
          .catch(() => {
            setMessages((prev) => prev.filter((m) => m.id !== assistantId));
            setError(t("common.error"));
          })
          .finally(() => setBusy(false));
        return;
      }

      if (
        !remote ||
        /^(oi|olá|ola|hi|hello|ajuda|help|minha lista|watchlist|mostras?|matin[eê]|diário|canais)[!.? ]*$/i.test(
          text.trim(),
        ) ||
        /\b\d{1,3}\s*(min\w*|m|h\d*|horas?|hours?)\b|meia hora|uma hora|half an hour|one hour|(?:até|before|by)\s+\d|\b(sem|without|exceto)\s+|nunca vi|unseen/i.test(
          text,
        ) ||
        (isPlayer && /^(volta|repete|rewind|replay)/i.test(text))
      )
        return localReply();
      const mediaHash = location.pathname.startsWith("/player/")
        ? location.pathname.split("/player/")[1]?.split("/")[0] || null
        : null;

      const finish = (payload: ChatDone) => {
        const finalText = handleSubtitleMarker(payload.message || "");
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantId
              ? { ...m, content: finalText, streaming: false }
              : m,
          ),
        );
        if (payload.conversation_id) setConversationId(payload.conversation_id);
        setBusy(false);
        setActiveTool(null);
      };

      abortRef.current = streamChat(
        {
          message: text,
          conversation_id: conversationId,
          current_page: location.pathname,
          current_media_hash: mediaHash,
        },
        {
          onToolCall: (name) => setActiveTool(name),
          onNavigate: (path) => setPendingNav(path),
          onToken: (token) =>
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantId ? { ...m, content: m.content + token } : m,
              ),
            ),
          onDone: finish,
          onError: (agentError: AgentError) => {
            if (
              !isPlayer &&
              !isHiddenMode() &&
              !/auth|login|401/i.test(agentError.message)
            ) {
              setActiveTool(null);
              localReply();
              return;
            }
            setMessages((prev) => prev.filter((m) => m.id !== assistantId));
            setError(
              agentError.message.startsWith("agent.")
                ? t(agentError.message)
                : agentError.message,
            );
            setBusy(false);
            setActiveTool(null);
          },
        },
      );
    },
    [
      busy,
      remote,
      isPlayer,
      pt,
      conversationId,
      location.pathname,
      cancelNavigation,
      handleSubtitleMarker,
      t,
    ],
  );

  useEffect(() => () => abortRef.current?.(), []);

  if (!visible) return null;

  const greeting = profile?.first_name
    ? t("agent.greetingNamed", { name: profile.first_name })
    : t("agent.greeting");

  return (
    <>
      {/* Floating orb */}
      <AnimatePresence>
        {!open && (isPlayer || remote) && (
          <motion.button
            type="button"
            onClick={() => setOpen(true)}
            initial={{ opacity: 0, scale: 0.8 }}
            animate={{ opacity: isPlayer ? 0.4 : 1, scale: 1 }}
            whileHover={{ opacity: 1, scale: 1.05 }}
            whileFocus={{ opacity: 1, scale: 1.05 }}
            exit={{ opacity: 0, scale: 0.8 }}
            className={`astra-orb fixed right-5 z-50 grid size-14 place-items-center rounded-full ${
              isPlayer ? "bottom-28 md:bottom-28" : "bottom-20 md:bottom-6"
            }`}
            style={{
              background: "var(--gradient-aurora)",
              boxShadow: "var(--shadow-glow)",
            }}
            aria-label={t("agent.open", { name: agentName })}
            title={t("agent.open", { name: agentName })}
          >
            <Iris />
          </motion.button>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {open && (
          <motion.div
            className="dialogue fixed inset-0 z-[60] flex items-end justify-center p-3 sm:items-center"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
          >
            <button
              type="button"
              aria-label={t("common.close")}
              className="absolute inset-0 bg-black/70 backdrop-blur-sm"
              onClick={() => setOpen(false)}
            />

            <motion.div
              role="dialog"
              aria-modal="true"
              aria-label={agentName}
              initial={{ opacity: 0, y: 24, scale: 0.98 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 24, scale: 0.98 }}
              transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
              className="conversation glass relative flex h-[min(78dvh,640px)] w-full max-w-2xl flex-col overflow-hidden rounded-2xl border"
              style={{ borderColor: "var(--color-border)" }}
            >
              <header
                className="flex items-center justify-between border-b px-5 py-3"
                style={{ borderColor: "var(--color-border)" }}
              >
                <div className="flex items-center gap-2">
                  <Iris />
                  <span className="font-display text-lg font-semibold">
                    {agentName}
                    {!remote && (
                      <small className="ml-2 text-text-muted">Local</small>
                    )}
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => setOpen(false)}
                  className="rounded-full px-2 py-1 text-sm text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                  aria-label={t("common.close")}
                >
                  ✕
                </button>
              </header>

              <div
                ref={scrollRef}
                className="flex-1 space-y-3 overflow-y-auto px-5 py-4"
              >
                {!messages.length && (
                  <div className="space-y-4 py-6 text-center">
                    <p className="greeting">{greeting}</p>
                    <p className="text-sm text-[var(--color-text-muted)]">
                      {remote
                        ? t("agent.hint")
                        : pt
                          ? "Busco por título, gênero, pessoa e tempo disponível."
                          : "I can search by title, genre, person and runtime."}
                    </p>
                    <div className="grid gap-2 sm:grid-cols-2">
                      {!remote &&
                        (pt
                          ? [
                              isPlayer
                                ? "Voltar 15 segundos"
                                : "Comédia de 90 min",
                              "Suspense que nunca vi",
                              "Minha lista",
                              "Mostras",
                            ]
                          : [
                              isPlayer
                                ? "Rewind 15 seconds"
                                : "Comedy under 90 min",
                              "Unseen thriller",
                              "Watchlist",
                              "Collections",
                            ]
                        ).map((label) => (
                          <button
                            key={label}
                            className="glass rounded-xl p-3 text-left text-sm hover:text-primary"
                            onClick={() => send(label)}
                          >
                            {label}
                          </button>
                        ))}
                      {remote &&
                        QUICK_ACTIONS.map((action) => (
                          <button
                            key={action.key}
                            type="button"
                            onClick={() =>
                              send(t(`agent.quick.${action.key}.prompt`))
                            }
                            className="glass rounded-xl border px-3 py-2 text-left text-sm transition hover:border-[var(--color-primary)]"
                            style={{ borderColor: "var(--color-border)" }}
                          >
                            <span className="mr-2" aria-hidden="true">
                              {action.icon}
                            </span>
                            {t(`agent.quick.${action.key}.label`)}
                          </button>
                        ))}
                    </div>
                  </div>
                )}

                {messages.map((message) => (
                  <div
                    key={message.id}
                    className={
                      message.role === "user"
                        ? "flex justify-end"
                        : "flex justify-start"
                    }
                  >
                    <div
                      className={[
                        "max-w-[85%] whitespace-pre-wrap rounded-2xl px-4 py-2 text-sm",
                        message.role === "user" ? "text-black" : "glass border",
                      ].join(" ")}
                      style={
                        message.role === "user"
                          ? { background: "var(--color-primary)" }
                          : { borderColor: "var(--color-border)" }
                      }
                    >
                      {message.content}
                      {message.picks?.map((pick) => (
                        <button
                          key={pick.hash}
                          className="jf-choice"
                          onClick={() => {
                            setOpen(false);
                            navigate(
                              (pick.type === "episode"
                                ? "/player/"
                                : "/filme/") + pick.hash,
                            );
                          }}
                        >
                          {pick.title} · {Math.ceil((pick.duration || 0) / 60)}{" "}
                          min
                        </button>
                      ))}
                      {message.to && (
                        <button
                          className="jf-link mt-3 block"
                          onClick={() => {
                            setOpen(false);
                            navigate(message.to!);
                          }}
                        >
                          {pt ? "Abrir" : "Open"}
                          <ArrowUpRight size={16} />
                        </button>
                      )}
                      {message.streaming && (
                        <span
                          className="ml-0.5 inline-block h-4 w-[2px] animate-pulse align-middle"
                          style={{ background: "var(--color-primary-hi)" }}
                        />
                      )}
                    </div>
                  </div>
                ))}

                {activeTool && (
                  <p className="text-xs text-[var(--color-text-muted)]">
                    {t(TOOL_LABEL_KEYS[activeTool] ?? "agent.tools.working")}
                  </p>
                )}

                {error && (
                  <p
                    className="rounded-xl border px-3 py-2 text-sm"
                    style={{
                      borderColor: "var(--color-danger)",
                      color: "var(--color-danger)",
                    }}
                    role="alert"
                  >
                    {error}
                  </p>
                )}
              </div>

              {pendingNav && (
                <div
                  className="border-t px-5 py-3"
                  style={{ borderColor: "var(--color-border)" }}
                >
                  <div className="mb-2 flex items-center justify-between text-sm">
                    <span>{navigationLabel}</span>
                    <button
                      type="button"
                      onClick={cancelNavigation}
                      className="text-xs underline text-[var(--color-text-muted)] hover:text-[var(--color-text)]"
                    >
                      {t("common.cancel")}
                    </button>
                  </div>
                  <div className="h-1 overflow-hidden rounded-full bg-white/10">
                    <div
                      className="h-full rounded-full transition-[width] duration-100"
                      style={{
                        width: `${navProgress}%`,
                        background: "var(--gradient-aurora)",
                      }}
                    />
                  </div>
                </div>
              )}

              <form
                className="flex items-end gap-2 border-t px-4 py-3"
                style={{ borderColor: "var(--color-border)" }}
                onSubmit={(event) => {
                  event.preventDefault();
                  send(input);
                }}
              >
                <textarea
                  ref={inputRef}
                  rows={1}
                  value={input}
                  onChange={(event) => setInput(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && !event.shiftKey) {
                      event.preventDefault();
                      send(input);
                    }
                  }}
                  placeholder={t("agent.placeholder", { name: agentName })}
                  aria-label={t("agent.placeholder", { name: agentName })}
                  className="max-h-28 flex-1 resize-none rounded-xl border bg-transparent px-3 py-2 text-sm outline-none focus-visible:border-[var(--color-primary)]"
                  style={{ borderColor: "var(--color-border)" }}
                />
                <button
                  type="submit"
                  disabled={busy || !input.trim()}
                  className="rounded-xl px-4 py-2 text-sm font-medium text-white disabled:opacity-40"
                  style={{ background: "var(--color-primary)" }}
                >
                  {busy ? t("agent.sending") : t("agent.send")}
                </button>
              </form>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  );
}
