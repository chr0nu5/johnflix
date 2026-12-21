import { useQuery } from "@tanstack/react-query";

import { apiClient } from "../lib/api";
import type { HomeMovie } from "../lib/types";

const STALE_MS = 5 * 60 * 1000;

/**
 * Recommendations powering the pause Orbit (and the X-Ray connection chip).
 * Contextual to the current movie: GET /movies/recommended/?hash=&limit=8 —
 * items carry `reason`, `reason_tag` and `score` (the "why" of each pick).
 * Shared react-query key so OrbitView + XRayPanel dedupe into one request.
 */
export function useOrbitRecommendations(hash: string | undefined) {
  return useQuery<HomeMovie[]>({
    queryKey: ["orbit-recommended", hash],
    enabled: !!hash,
    staleTime: STALE_MS,
    queryFn: async () => {
      const data = await apiClient.get<unknown>("/movies/recommended/", {
        hash,
        limit: 8,
      });
      if (Array.isArray(data)) return data as HomeMovie[];
      const results = (data as { results?: HomeMovie[] } | null)?.results;
      return Array.isArray(results) ? results : [];
    },
  });
}
