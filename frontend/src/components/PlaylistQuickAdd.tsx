import { Check, ListPlus, Plus } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { KeyboardEvent, MouseEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type PlaylistItemKind,
  useCreatePlaylist,
  usePlaylistMembership,
  useUserPlaylists,
} from "../lib/playlists";

/**
 * Card-level "add to playlist": glass round trigger opening the user's
 * playlists, with membership check-toggles and an inline "new playlist"
 * creator. Portal-rendered, so it lives safely inside <Link> cards.
 */
export function PlaylistQuickAdd({
  itemHash,
  kind,
  showLabel = false,
  className = "",
}: {
  itemHash: string;
  kind: PlaylistItemKind;
  showLabel?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState("");
  const [creating, setCreating] = useState(false);

  const playlists = useUserPlaylists(open);
  const create = useCreatePlaylist();
  const membership = usePlaylistMembership();

  /* Local optimistic membership overrides while mutations are in flight. */
  const [overrides, setOverrides] = useState<Record<string, boolean>>({});

  const stop = (event: MouseEvent) => {
    event.preventDefault();
    event.stopPropagation();
  };

  const isMember = (
    hash: string,
    movies: { hash: string }[] = [],
    series: { hash: string }[] = [],
  ) =>
    overrides[hash] ??
    (kind === "media" ? series : movies).some(
      (item) => item.hash === itemHash,
    );

  const toggle = (playlistHash: string, currentlyMember: boolean) => {
    setOverrides((prev) => ({ ...prev, [playlistHash]: !currentlyMember }));
    membership.mutate(
      { playlistHash, itemHash, kind, add: !currentlyMember },
      {
        onError: () =>
          setOverrides((prev) => ({ ...prev, [playlistHash]: currentlyMember })),
      },
    );
  };

  const submitDraft = () => {
    const name = draft.trim();
    if (!name || create.isPending) return;
    create.mutate(name, {
      onSuccess: (playlist) => {
        setDraft("");
        setCreating(false);
        toggle(playlist.hash, false);
      },
    });
  };

  const onDraftKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    event.stopPropagation();
    if (event.key === "Enter") {
      event.preventDefault();
      submitDraft();
    }
    if (event.key === "Escape") {
      setCreating(false);
    }
  };

  return (
    <DropdownMenu.Root modal={false} open={open} onOpenChange={setOpen}>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          onClick={stop}
          aria-label={t("playlists.addTo")}
          title={t("playlists.addTo")}
          className={`glass ${showLabel ? "inline-flex h-11 items-center gap-2 rounded-pill px-5 text-sm font-semibold" : "grid size-9 place-items-center rounded-full"} text-text transition hover:scale-[1.03] hover:border-primary data-[state=open]:border-primary data-[state=open]:text-primary-hi ${className}`}
        >
          <ListPlus size={15} aria-hidden="true" />
          {showLabel ? t("playlists.addTo") : null}
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={8}
          onClick={(event) => event.stopPropagation()}
          className="glass z-50 w-60 rounded-card border border-border bg-surface-glass p-1.5 shadow-card backdrop-blur-xl"
        >
          <p className="px-3 pb-1 pt-2 text-[11px] font-semibold uppercase tracking-wider text-text-muted">
            {t("playlists.addTo")}
          </p>

          <div className="no-scrollbar max-h-52 overflow-y-auto">
            {playlists.isPending ? (
              <p className="px-3 py-2 text-xs text-text-muted">
                {t("common.loading")}
              </p>
            ) : (playlists.data ?? []).length === 0 && !creating ? (
              <p className="px-3 py-2 text-xs text-text-muted">
                {t("playlists.emptyHint")}
              </p>
            ) : (
              (playlists.data ?? []).map((playlist) => {
                const member = isMember(
                  playlist.hash,
                  playlist.movies,
                  playlist.series,
                );
                return (
                  <DropdownMenu.Item
                    key={playlist.hash}
                    onSelect={(event) => {
                      event.preventDefault(); // keep the menu open
                      toggle(playlist.hash, member);
                    }}
                    className={`flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm outline-none transition data-[highlighted]:bg-white/10 ${
                      member ? "text-primary-hi" : "text-text"
                    }`}
                  >
                    <span className="truncate">{playlist.name}</span>
                    {member ? <Check size={14} aria-hidden="true" /> : null}
                  </DropdownMenu.Item>
                );
              })
            )}
          </div>

          <DropdownMenu.Separator className="my-1 h-px bg-border" />

          {creating ? (
            <div className="flex items-center gap-1.5 p-1.5">
              <input
                autoFocus
                value={draft}
                onChange={(event) => setDraft(event.target.value)}
                onKeyDown={onDraftKeyDown}
                placeholder={t("playlists.namePlaceholder")}
                maxLength={255}
                className="w-full rounded-lg border border-border bg-black/30 px-3 py-1.5 text-sm text-text outline-none focus:border-primary"
              />
              <button
                type="button"
                onClick={submitDraft}
                disabled={!draft.trim() || create.isPending}
                aria-label={t("playlists.create")}
                className="grid size-8 shrink-0 place-items-center rounded-lg bg-primary text-white transition hover:bg-primary-hi disabled:opacity-50"
              >
                <Check size={14} aria-hidden="true" />
              </button>
            </div>
          ) : (
            <DropdownMenu.Item
              onSelect={(event) => {
                event.preventDefault();
                setCreating(true);
              }}
              className="flex cursor-pointer items-center gap-2 rounded-lg px-3 py-2 text-sm font-medium text-text outline-none transition data-[highlighted]:bg-white/10"
            >
              <Plus size={14} className="text-primary-hi" aria-hidden="true" />
              {t("playlists.new")}
            </DropdownMenu.Item>
          )}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}
