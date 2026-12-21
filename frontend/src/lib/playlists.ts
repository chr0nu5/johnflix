import {
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { apiClient } from "./api";
import type { UserPlaylist } from "./types";

const KEY = ["user-playlists"];
export type PlaylistItemKind = "movie" | "media";

export function useUserPlaylists(enabled = true) {
  return useQuery({
    queryKey: KEY,
    queryFn: () => apiClient.get<UserPlaylist[]>("/user/playlists/"),
    enabled,
  });
}

export function useCreatePlaylist() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (name: string) =>
      apiClient.post<UserPlaylist>("/user/playlists/", { name }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: KEY });
    },
  });
}

export function useRenamePlaylist() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ hash, name }: { hash: string; name: string }) =>
      apiClient.patch<UserPlaylist>(`/user/playlists/${hash}/`, { name }),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: KEY });
    },
  });
}

export function useDeletePlaylist() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (hash: string) =>
      apiClient.delete<void>(`/user/playlists/${hash}/`),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: KEY });
    },
  });
}

export function usePlaylistMembership() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      playlistHash,
      itemHash,
      kind,
      add,
    }: {
      playlistHash: string;
      itemHash: string;
      kind: PlaylistItemKind;
      add: boolean;
    }) => {
      const noun = kind === "media" ? "media" : "movie";
      const field = kind === "media" ? "media_hash" : "movie_hash";
      return apiClient.post(
        `/user/playlists/${playlistHash}/${add ? `add-${noun}` : `remove-${noun}`}/`,
        { [field]: itemHash },
      );
    },
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: KEY });
    },
  });
}
