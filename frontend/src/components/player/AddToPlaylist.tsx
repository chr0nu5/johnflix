import { Check, ChevronDown, ListPlus, Plus } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";

import { apiClient } from "../../lib/api";
import type { UserPlaylist } from "../../lib/types";

interface AddToPlaylistProps {
  movieHash: string;
}

/**
 * X-Ray "add to playlist": inline glass list of the user's playlists;
 * clicking toggles membership (POST add-movie / remove-movie).
 */
export function AddToPlaylist({ movieHash }: AddToPlaylistProps) {
  const { t } = useTranslation();
  const reduceMotion = useReducedMotion();
  const [open, setOpen] = useState(false);
  const [playlists, setPlaylists] = useState<UserPlaylist[] | null>(null);
  const [membership, setMembership] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    setOpen(false);
    setPlaylists(null);
    setMembership({});
    setCreating(false);
    setDraft("");
  }, [movieHash]);

  useEffect(() => {
    if (!open || playlists !== null) return;
    let cancelled = false;
    apiClient
      .get<UserPlaylist[]>("/user/playlists/")
      .then((response) => {
        if (cancelled) return;
        setPlaylists(response);
        const initial: Record<string, boolean> = {};
        response.forEach((playlist) => {
          initial[playlist.hash] = (playlist.movies || []).some(
            (item) => item.hash === movieHash,
          );
        });
        setMembership(initial);
      })
      .catch(() => {
        if (!cancelled) setPlaylists([]);
      });
    return () => {
      cancelled = true;
    };
  }, [open, playlists, movieHash]);

  const toggleMembership = async (playlist: UserPlaylist) => {
    if (busy) return;
    setBusy(playlist.hash);
    const inPlaylist = membership[playlist.hash];
    try {
      await apiClient.post(
        `/user/playlists/${playlist.hash}/${inPlaylist ? "remove-movie" : "add-movie"}/`,
        { movie_hash: movieHash },
      );
      setMembership((prev) => ({ ...prev, [playlist.hash]: !inPlaylist }));
    } catch (error) {
      console.error("Error updating playlist:", error);
    } finally {
      setBusy(null);
    }
  };

  /* Inline creation: POST the new playlist, then add the current movie. */
  const [creating, setCreating] = useState(false);
  const [draft, setDraft] = useState("");

  const createAndAdd = async () => {
    const name = draft.trim();
    if (!name || busy) return;
    setBusy("__create__");
    try {
      const playlist = await apiClient.post<UserPlaylist>(
        "/user/playlists/",
        { name },
      );
      await apiClient.post(`/user/playlists/${playlist.hash}/add-movie/`, {
        movie_hash: movieHash,
      });
      setPlaylists((prev) => [playlist, ...(prev ?? [])]);
      setMembership((prev) => ({ ...prev, [playlist.hash]: true }));
      setDraft("");
      setCreating(false);
    } catch (error) {
      console.error("Error creating playlist:", error);
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="glass rounded-2xl p-2">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="flex w-full items-center justify-between gap-3 rounded-xl px-2.5 py-2 text-left text-sm font-semibold transition-colors hover:bg-white/10"
      >
        <span className="flex items-center gap-2.5">
          <ListPlus size={17} className="text-primary-hi" aria-hidden="true" />
          {t("player.playlistMenu.add")}
        </span>
        <ChevronDown
          size={15}
          className={`text-text-muted transition-transform duration-200 ${
            open ? "rotate-180" : ""
          }`}
          aria-hidden="true"
        />
      </button>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            initial={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
            animate={
              reduceMotion ? { opacity: 1 } : { opacity: 1, height: "auto" }
            }
            exit={reduceMotion ? { opacity: 0 } : { opacity: 0, height: 0 }}
            transition={{ duration: 0.22, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="no-scrollbar mt-1 flex max-h-44 flex-col gap-0.5 overflow-y-auto px-0.5 pb-1">
              {playlists === null ? (
                <p className="px-2.5 py-2 text-xs text-text-muted">
                  {t("common.loading")}
                </p>
              ) : playlists.length === 0 ? (
                <p className="px-2.5 py-2 text-xs text-text-muted">
                  {t("player.playlistMenu.empty")}
                </p>
              ) : (
                playlists.map((playlist) => (
                  <button
                    key={playlist.hash}
                    type="button"
                    disabled={busy === playlist.hash}
                    onClick={() => void toggleMembership(playlist)}
                    className={`flex items-center justify-between gap-3 rounded-lg px-2.5 py-1.5 text-left text-sm transition-colors hover:bg-white/10 disabled:opacity-50 ${
                      membership[playlist.hash]
                        ? "text-primary-hi"
                        : "text-text"
                    }`}
                  >
                    <span className="truncate">{playlist.name}</span>
                    {membership[playlist.hash] && (
                      <Check size={14} aria-hidden="true" />
                    )}
                  </button>
                ))
              )}
            </div>

            {/* Inline "new playlist" creator */}
            <div className="mt-1 border-t border-border px-0.5 pt-1.5 pb-1">
              {creating ? (
                <div className="flex items-center gap-1.5">
                  <input
                    autoFocus
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    onKeyDown={(event) => {
                      event.stopPropagation();
                      if (event.key === "Enter") {
                        event.preventDefault();
                        void createAndAdd();
                      }
                      if (event.key === "Escape") setCreating(false);
                    }}
                    placeholder={t("playlists.namePlaceholder")}
                    maxLength={255}
                    className="w-full rounded-lg border border-border bg-black/30 px-3 py-1.5 text-sm text-text outline-none focus:border-primary"
                  />
                  <button
                    type="button"
                    onClick={() => void createAndAdd()}
                    disabled={!draft.trim() || busy === "__create__"}
                    aria-label={t("playlists.create")}
                    className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-white transition hover:bg-primary-hi disabled:opacity-50"
                  >
                    <Check size={14} aria-hidden="true" />
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  onClick={() => setCreating(true)}
                  className="flex w-full items-center gap-2 rounded-lg px-2.5 py-1.5 text-left text-sm font-medium text-text transition-colors hover:bg-white/10"
                >
                  <Plus size={14} className="text-primary-hi" aria-hidden="true" />
                  {t("playlists.new")}
                </button>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
