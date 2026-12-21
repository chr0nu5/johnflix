import i18n from "i18next";
import LanguageDetector from "i18next-browser-languagedetector";
import { initReactI18next } from "react-i18next";

import en from "./en.json";
import enAstra from "./en.astra.json";
import enDiscovery from "./en.discovery.json";
import enPages from "./en.pages.json";
import enPlayer from "./en.player.json";
import ptBR from "./pt-BR.json";
import ptBRAstra from "./pt-BR.astra.json";
import ptBRDiscovery from "./pt-BR.discovery.json";
import ptBRPages from "./pt-BR.pages.json";
import ptBRPlayer from "./pt-BR.player.json";

export const LOCALE_STORAGE_KEY = "nova_locale";

// Translations are split per feature scope so they can be maintained
// independently; scope files are merged into a single flat namespace.
const bundle = (...parts: Record<string, unknown>[]) =>
  Object.assign({}, ...parts) as Record<string, unknown>;

i18n
  .use(LanguageDetector)
  .use(initReactI18next)
  .init({
    resources: {
      en: { translation: bundle(en, enPlayer, enDiscovery, enAstra, enPages) },
      "pt-BR": {
        translation: bundle(ptBR, ptBRPlayer, ptBRDiscovery, ptBRAstra, ptBRPages),
      },
    },
    fallbackLng: "pt-BR",
    supportedLngs: ["en", "pt-BR"],
    interpolation: { escapeValue: false },
    detection: {
      order: ["localStorage", "querystring", "navigator"],
      lookupQuerystring: "lang",
      lookupLocalStorage: LOCALE_STORAGE_KEY,
      caches: ["localStorage"],
    },
  });

const updateLanguage=(language:string)=>{document.documentElement.lang=language};
updateLanguage(i18n.language || "pt-BR");
i18n.on("languageChanged", updateLanguage);

export default i18n;
