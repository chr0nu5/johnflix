"use strict";

/**
 * Runs before the production bundle and only normalizes authentication state.
 * Nothing is exposed to the page or to Node.
 */

const AUTH_SCHEMA_VERSION = "2";
const AUTH_SCHEMA_KEY = "jf_desktop_auth_schema";
const ACCESS_TOKEN_KEY = "jf_access_token";
const REFRESH_TOKEN_KEY = "jf_refresh_token";
const TOKEN_TIMESTAMP_KEY = "jf_token_timestamp";
const LEGACY_KEYS = {
  [ACCESS_TOKEN_KEY]: ["access_token", "accessToken"],
  [REFRESH_TOKEN_KEY]: ["refresh_token", "refreshToken"],
  [TOKEN_TIMESTAMP_KEY]: ["token_timestamp", "tokenTimestamp"],
};

function tokenIsExpired(token, leewaySeconds = 0) {
  try {
    const encodedPayload = token.split(".")[1];
    if (!encodedPayload) return true;
    const normalized = encodedPayload.replace(/-/g, "+").replace(/_/g, "/");
    const padded = normalized.padEnd(Math.ceil(normalized.length / 4) * 4, "=");
    const payload = JSON.parse(atob(padded));
    return (
      typeof payload.exp !== "number" ||
      payload.exp * 1000 <= Date.now() + leewaySeconds * 1000
    );
  } catch (_error) {
    return true;
  }
}

function removeAuthKeys() {
  [ACCESS_TOKEN_KEY, REFRESH_TOKEN_KEY, TOKEN_TIMESTAMP_KEY].forEach((key) =>
    localStorage.removeItem(key)
  );
  Object.values(LEGACY_KEYS).flat().forEach((key) => localStorage.removeItem(key));
}

function normalizeAuthStorage() {
  try {
    for (const [target, aliases] of Object.entries(LEGACY_KEYS)) {
      if (!localStorage.getItem(target)) {
        const legacyValue = aliases
          .map((key) => localStorage.getItem(key))
          .find(Boolean);
        if (legacyValue) localStorage.setItem(target, legacyValue);
      }
      aliases.forEach((key) => localStorage.removeItem(key));
    }

    const refreshToken = localStorage.getItem(REFRESH_TOKEN_KEY);
    if (refreshToken && tokenIsExpired(refreshToken)) {
      removeAuthKeys();
    } else {
      const accessToken = localStorage.getItem(ACCESS_TOKEN_KEY);
      if (accessToken && tokenIsExpired(accessToken, 30)) {
        localStorage.removeItem(ACCESS_TOKEN_KEY);
      }
    }

    localStorage.setItem(AUTH_SCHEMA_KEY, AUTH_SCHEMA_VERSION);
  } catch (_error) {
    /* Storage can be unavailable on initial about:blank; main has a fallback. */
  }
}

normalizeAuthStorage();
window.addEventListener("pageshow", normalizeAuthStorage);
