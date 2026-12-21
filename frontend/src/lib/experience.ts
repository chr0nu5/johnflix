import { isHiddenMode } from "./hidden";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { apiClient } from "./api";
import type { HomeMovie } from "./types";

export interface Library {
  hash: string;
  name: string;
  count: number;
  cover: string | null;
  items: HomeMovie[];
}
export function useLibraries(hash?: string) {
  return useQuery({
    queryKey: ["libraries", hash ?? null],
    queryFn: () =>
      apiClient.get<{ libraries: Library[] }>(
        "/discovery/libraries/",
        hash ? { library: hash } : {},
      ),
    staleTime: 120000,
    select: (data) => data.libraries,
  });
}
export type Vote = { favorite: boolean; rating: number };
export type ScreeningItem = HomeMovie &
  Vote & {
    type: "movie" | "episode";
    series_hash?: string;
    season?: number;
    number?: number;
    storyboard?: string | null;
    height?: number;
    has_subtitle?: boolean;
  };
export function useScreening(hash: string) {
  return useQuery({
    queryKey: ["screening", hash],
    queryFn: () => apiClient.get<ScreeningItem>(`/screening/${hash}/`),
    enabled: !!hash,
    staleTime: 60000,
    retry: 1,
  });
}
export function useVote(hash: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (change: Partial<Vote>) =>
      apiClient.post<Vote>(`/screening/${hash}/`, {
        ...change,
        hidden: isHiddenMode(),
      }),
    onSuccess: (vote) => {
      client.setQueryData<ScreeningItem>(
        ["screening", hash],
        (prev) => prev && { ...prev, ...vote },
      );
      for (const key of [
        "favorites",
        "home-feed",
        "network",
        "pulso",
        "explore-deck",
        "similar",
      ])
        void client.invalidateQueries({ queryKey: [key] });
    },
  });
}
