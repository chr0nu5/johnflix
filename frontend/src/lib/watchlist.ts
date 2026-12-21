import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { isHiddenMode } from "./hidden";
import { apiClient } from "./api";

export type WatchlistKind = "movie" | "episode" | "media";

/**
 * Optimistic watchlist toggle shared by cards, detail pages and the player.
 * POST to the matching movie, episode or series toggle endpoint.
 */
export function useWatchlistToggle(
  hash: string,
  kind: WatchlistKind,
  initial?: boolean,
) {
  const queryClient = useQueryClient();
  const [inWatchlist, setInWatchlist] = useState<boolean>(Boolean(initial));

  useEffect(() => {
    setInWatchlist(Boolean(initial));
  }, [hash, initial]);
  const mutation = useMutation({
    mutationFn: () =>
      apiClient.post<{ in_watchlist: boolean }>(
        `/${kind === "episode" ? "episodes" : kind === "media" ? "media" : "movies"}/${hash}/toggle-watchlist/`,
        { hidden: isHiddenMode() },
      ),
    onMutate: () => {
      setInWatchlist((value) => !value);
    },
    onSuccess: (data) => {
      setInWatchlist(data.in_watchlist);
      void queryClient.invalidateQueries({ queryKey: ["watchlist"] });
      for (const key of [
        "home-feed",
        "movies",
        "network",
        "screening",
        "libraries",
        "favorites",
        "content-media-all",
        "film",
        "pulso",
        "similar",
        "discovery-collections",
      ]) {
        void queryClient.invalidateQueries({ queryKey: [key] });
      }
    },
    onError: () => {
      setInWatchlist((value) => !value);
    },
  });

  return {
    inWatchlist,
    pending: mutation.isPending,
    toggle: () => mutation.mutate(),
  };
}
