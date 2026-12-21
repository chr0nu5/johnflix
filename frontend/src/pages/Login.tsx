import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff } from "lucide-react";
import { FormEvent, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { BrandLogo } from "../components/BrandLogo";
import { apiClient } from "../lib/api";
import { applyModeAttribute } from "../lib/hidden";
import type { UserProfile } from "../lib/types";

export default function Login() {
  const { t, i18n } = useTranslation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  /* Already signed in (valid tokens)? Straight to home. */
  useEffect(() => {
    let cancelled = false;
    if (!apiClient.isAuthenticated()) {
      return;
    }
    apiClient
      .get<UserProfile>("/profile/")
      .then(() => {
        if (!cancelled) {
          navigate("/", { replace: true });
        }
      })
      .catch(() => {
        /* stay on login */
      });
    return () => {
      cancelled = true;
    };
  }, [navigate]);

  const onSubmit = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);

    if (!email.trim() || !password) {
      setError(t("login.errorRequired"));
      return;
    }

    setSubmitting(true);
    try {
      /* Legacy contract: the email is sent as `username`. */
      await apiClient.login({ username: email.trim(), password });
      const profile = await apiClient.get<UserProfile>("/profile/");
      localStorage.setItem(
        "is_superuser",
        profile.is_superuser ? "true" : "false",
      );
      if (!profile.is_superuser) {
        localStorage.setItem("hidden", "false");
      }
      applyModeAttribute();
      queryClient.clear();
      queryClient.setQueryData(["profile"], profile);
      navigate("/", { replace: true });
    } catch {
      setError(t("login.errorInvalid"));
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="jf-login">
      <div className="login-photo" aria-hidden="true">
        <div className="login-rays">
          {Array.from({ length: 44 }, (_, i) => (
            <i key={i} style={{ transform: `rotate(${(i * 360) / 44}deg)` }} />
          ))}
        </div>
      </div>
      <div className="jf-login-panel">
        <BrandLogo size={34} />
        <h1 className="jf-display">
          {i18n.language.startsWith("pt") ? (
            <>
              A sessão <em>é sua.</em>
            </>
          ) : (
            <>
              Your <em>screening.</em>
            </>
          )}
        </h1>
        <form onSubmit={onSubmit} noValidate className="flex flex-col gap-4">
          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium uppercase tracking-wider text-text-muted">
              {i18n.language.startsWith("pt")
                ? "Usuário ou e-mail"
                : "Username or email"}
            </span>
            <input
              type="text"
              autoCapitalize="none"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              className="rounded-card border border-border bg-bg-elevated px-4 py-3 text-sm text-text outline-none transition placeholder:text-text-muted/60 focus:border-primary"
            />
          </label>

          <label className="flex flex-col gap-1.5">
            <span className="text-xs font-medium uppercase tracking-wider text-text-muted">
              {t("login.password")}
            </span>
            <div className="relative">
              <input
                type={showPassword ? "text" : "password"}
                autoComplete="current-password"
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                className="w-full rounded-card border border-border bg-bg-elevated px-4 py-3 pr-12 text-sm text-text outline-none transition focus:border-primary"
                placeholder="••••••••"
              />
              <button
                type="button"
                onClick={() => setShowPassword((value) => !value)}
                aria-label={
                  showPassword
                    ? t("login.hidePassword")
                    : t("login.showPassword")
                }
                className="absolute inset-y-0 right-0 flex items-center px-4 text-text-muted transition hover:text-text"
              >
                {showPassword ? (
                  <EyeOff size={17} aria-hidden="true" />
                ) : (
                  <Eye size={17} aria-hidden="true" />
                )}
              </button>
            </div>
          </label>

          {error ? (
            <p
              role="alert"
              className="rounded-card border border-danger/30 bg-danger/10 px-4 py-2.5 text-sm text-danger"
            >
              {error}
            </p>
          ) : null}

          <button
            type="submit"
            disabled={submitting}
            className="jf-play mt-2 rounded-pill px-4 py-3 text-sm font-semibold text-white transition hover:shadow-glow disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? t("login.signingIn") : t("login.submit")}
          </button>
        </form>
      </div>
    </div>
  );
}
