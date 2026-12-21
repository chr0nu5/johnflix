import axios from "axios";
import {
  createContext,
  ReactNode,
  useContext,
  useEffect,
  useState,
} from "react";

import { Splash } from "../components/Splash";
import { API_BASE_URL } from "./api";
import { isHiddenMode } from "./hidden";
import type { SiteConfig } from "./types";

export const DEFAULT_CONFIG: SiteConfig = {
  brand: {
    name: "JohnFLIX",
    tagline: "",
    logo_url: null,
    icon_url: null,
  },
  theme: {
    primary_color: "",
    accent_color: "",
  },
  agent: {
    name: "Astra",
    enabled: false,
  },
  locales: {
    default: "en",
    available: ["en", "pt-BR"],
  },
  features: { photos: true },
  cdn_base: "",
};

interface SiteConfigContextValue {
  config: SiteConfig;
  loading: boolean;
}

const SiteConfigContext = createContext<SiteConfigContextValue>({
  config: DEFAULT_CONFIG,
  loading: true,
});

function mergeConfig(remote: Partial<SiteConfig> | null): SiteConfig {
  if (!remote) {
    return DEFAULT_CONFIG;
  }
  return {
    brand: { ...DEFAULT_CONFIG.brand, ...remote.brand },
    theme: { ...DEFAULT_CONFIG.theme, ...remote.theme },
    agent: { ...DEFAULT_CONFIG.agent, ...remote.agent },
    locales: { ...DEFAULT_CONFIG.locales, ...remote.locales },
    features: { ...DEFAULT_CONFIG.features, ...remote.features },
    cdn_base: remote.cdn_base ?? DEFAULT_CONFIG.cdn_base,
  };
}

function applyBranding(config: SiteConfig): void {
  document.title = config.brand.name;

  /* Runtime theme override — skipped in restricted mode so the wine
   * accent always wins there. */
  if (!isHiddenMode()) {
    const root = document.documentElement;
    if (config.theme.primary_color) {
      root.style.setProperty("--color-primary", config.theme.primary_color);
      root.style.setProperty("--color-primary-hi", config.theme.primary_color);
    }
    if (config.theme.accent_color) {
      root.style.setProperty("--color-accent", config.theme.accent_color);
    }
  }

  if (config.brand.icon_url) {
    let link = document.querySelector<HTMLLinkElement>("link[rel='icon']");
    if (!link) {
      link = document.createElement("link");
      link.rel = "icon";
      document.head.appendChild(link);
    }
    link.href = config.brand.icon_url;
  }
}

/** Fetches GET /config/ on boot and exposes it app-wide. */
export function ConfigProvider({ children }: { children: ReactNode }) {
  const [config, setConfig] = useState<SiteConfig>(DEFAULT_CONFIG);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let cancelled = false;

    axios
      .get<SiteConfig>(`${API_BASE_URL}/config/`, { timeout: 10000 })
      .then((response) => {
        if (cancelled) {
          return;
        }
        const merged = mergeConfig(response.data);
        setConfig(merged);
        applyBranding(merged);
      })
      .catch(() => {
        if (!cancelled) {
          applyBranding(DEFAULT_CONFIG);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <SiteConfigContext.Provider value={{ config, loading }}>
      {loading ? <Splash /> : children}
    </SiteConfigContext.Provider>
  );
}

export function useSiteConfig(): SiteConfigContextValue {
  return useContext(SiteConfigContext);
}
