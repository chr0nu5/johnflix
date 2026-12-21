import { useQuery } from "@tanstack/react-query";
import { ReactNode, useEffect } from "react";
import { Navigate } from "react-router";

import { apiClient } from "../lib/api";
import { applyModeAttribute } from "../lib/hidden";
import type { UserProfile } from "../lib/types";
import { Splash } from "./Splash";

export function useProfile(enabled = true) {
  return useQuery<UserProfile>({
    queryKey: ["profile"],
    queryFn: () => apiClient.get<UserProfile>("/profile/"),
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: false,
  });
}

/**
 * Real route guard: requires stored tokens, then validates the session
 * against GET /profile/ (cached). Persists is_superuser for the hidden
 * mode anti-spoof check exactly like the legacy app.
 */
export function RequireAuth({ children }: { children: ReactNode }) {
  const authenticated = apiClient.isAuthenticated();
  const { data: profile, isPending, isError } = useProfile(authenticated);

  useEffect(() => {
    if (!profile) {
      return;
    }
    localStorage.setItem(
      "is_superuser",
      profile.is_superuser ? "true" : "false",
    );
    if (!profile.is_superuser) {
      localStorage.setItem("hidden", "false");
    }
    applyModeAttribute();
  }, [profile]);

  if (!authenticated) {
    return <Navigate to="/login" replace />;
  }
  if (isPending) {
    return <Splash />;
  }
  if (isError) {
    return <Navigate to="/login" replace />;
  }
  return <>{children}</>;
}

/** Superuser-only routes (/photos*). Must be nested inside RequireAuth. */
export function RequireSuperuser({ children }: { children: ReactNode }) {
  const { data: profile, isPending } = useProfile();

  if (isPending) {
    return <Splash />;
  }
  if (!profile?.is_superuser) {
    return <Navigate to="/" replace />;
  }
  return <>{children}</>;
}
