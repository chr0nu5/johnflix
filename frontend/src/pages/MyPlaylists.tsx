import { Pencil, Plus, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { NameDialog } from "../components/NameDialog";
import {
  EmptyState,
  ErrorState,
  Page,
  RailSkeleton,
} from "../components/PageStates";
import { Rail } from "../components/Rail";
import { ListToolbar } from "../components/SortSelect";
import {
  useCreatePlaylist,
  useDeletePlaylist,
  usePlaylistMembership,
  useRenamePlaylist,
  useUserPlaylists,
} from "../lib/playlists";
import type { UserPlaylist } from "../lib/types";

/** Two-step destructive button: first click arms it, second confirms. */
function DeleteButton({
  onConfirm,
  label,
  confirmLabel,
}: {
  onConfirm: () => void;
  label: string;
  confirmLabel: string;
}) {
  const [armed, setArmed] = useState(false);
  const timer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timer.current) window.clearTimeout(timer.current);
    },
    [],
  );

  const onClick = () => {
    if (armed) {
      onConfirm();
      return;
    }
    setArmed(true);
    timer.current = window.setTimeout(() => setArmed(false), 3000);
  };

  return (
    <button
      type="button"
      onClick={onClick}
      aria-label={label}
      title={label}
      className={`inline-flex items-center gap-1.5 rounded-pill px-3 py-1.5 text-xs font-semibold transition ${
        armed
          ? "bg-danger text-white"
          : "glass text-text-muted hover:text-danger"
      }`}
    >
      <Trash2 size={13} aria-hidden="true" />
      {armed ? confirmLabel : null}
    </button>
  );
}

export default function MyPlaylists() {
  const { t } = useTranslation();
  const { data, isPending, isError, refetch } = useUserPlaylists();

  const create = useCreatePlaylist();
  const rename = useRenamePlaylist();
  const remove = useDeletePlaylist();
  const membership = usePlaylistMembership();

  const [createOpen, setCreateOpen] = useState(false);
  const [renaming, setRenaming] = useState<UserPlaylist | null>(null);

  const playlists = data ?? [];

  return (
    <Page className="px-0">
      <div className="px-[4vw]">
        <ListToolbar title={t("playlistsPage.title")}>
          <button
            type="button"
            onClick={() => setCreateOpen(true)}
            className="inline-flex items-center gap-2 rounded-pill bg-primary px-5 py-2.5 text-sm font-semibold text-white shadow-glow transition hover:bg-primary-hi"
          >
            <Plus size={15} aria-hidden="true" />
            {t("playlists.new")}
          </button>
        </ListToolbar>
      </div>

      {isPending ? (
        <>
          <RailSkeleton />
          <RailSkeleton />
        </>
      ) : isError ? (
        <ErrorState onRetry={() => refetch()} />
      ) : playlists.length === 0 ? (
        <EmptyState
          action={{ to: "/movies", label: t("nav.movies") }}
          message={t("playlistsPage.empty")}
        />
      ) : (
        playlists.map((playlist) => {
          const items = [
            ...(playlist.movies ?? []),
            ...(playlist.series ?? []).map((item) => ({
              ...item,
              type: "media",
            })),
          ];
          return (
            <Rail
              key={playlist.hash}
              title={`${playlist.name} · ${t("playlistsPage.titles", {
                count: items.length,
              })}`}
              items={items}
              headerAction={
                <span className="flex shrink-0 items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => setRenaming(playlist)}
                    aria-label={t("playlists.rename")}
                    title={t("playlists.rename")}
                    className="glass grid size-8 place-items-center rounded-full text-text-muted transition hover:text-text"
                  >
                    <Pencil size={13} aria-hidden="true" />
                  </button>
                  <DeleteButton
                    label={t("playlists.delete")}
                    confirmLabel={t("playlists.confirmDelete")}
                    onConfirm={() => remove.mutate(playlist.hash)}
                  />
                </span>
              }
              itemAction={(item) => (
                <button
                  type="button"
                  onClick={(event) => {
                    event.preventDefault();
                    event.stopPropagation();
                    membership.mutate({
                      playlistHash: playlist.hash,
                      itemHash: item.hash,
                      kind: item.type === "media" ? "media" : "movie",
                      add: false,
                    });
                  }}
                  aria-label={t("playlists.removeItem")}
                  title={t("playlists.removeItem")}
                  className="glass grid size-8 place-items-center rounded-full text-text-muted transition hover:border-danger hover:text-danger"
                >
                  <X size={13} aria-hidden="true" />
                </button>
              )}
            />
          );
        })
      )}

      <NameDialog
        open={createOpen}
        title={t("playlists.createTitle")}
        confirmLabel={t("playlists.create")}
        pending={create.isPending}
        onClose={() => setCreateOpen(false)}
        onConfirm={(name) =>
          create.mutate(name, { onSuccess: () => setCreateOpen(false) })
        }
      />

      <NameDialog
        open={renaming !== null}
        title={t("playlists.renameTitle")}
        initialValue={renaming?.name ?? ""}
        confirmLabel={t("playlists.rename")}
        pending={rename.isPending}
        onClose={() => setRenaming(null)}
        onConfirm={(name) => {
          if (!renaming) return;
          rename.mutate(
            { hash: renaming.hash, name },
            { onSuccess: () => setRenaming(null) },
          );
        }}
      />
    </Page>
  );
}
