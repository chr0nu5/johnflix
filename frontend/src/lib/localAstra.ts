import { apiClient } from "./api";
import type { HomeMovie } from "./types";

export type LocalAnswer = {
  content: string;
  picks?: (Pick<HomeMovie, "hash" | "title" | "duration"> & {
    type?: string;
  })[];
  to?: string;
};

/** No model, chat log or external request. Only a catalogue query when needed. */
export async function localAstra(
  text: string,
  player: boolean,
  pt: boolean,
): Promise<LocalAnswer> {
  const words = text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
  const say = (br: string, en: string) => (pt ? br : en);
  if (player && /\b(volta|voltar|repete|repetir|rewind|replay)\b/.test(words)) {
    const seconds = Math.min(120, Number(words.match(/\d+/)?.[0]) || 15);
    window.dispatchEvent(new CustomEvent("astra:rewind", { detail: seconds }));
    return {
      content: say(
        `Voltei ${seconds} segundos.`,
        `Rewound ${seconds} seconds.`,
      ),
    };
  }
  if (/^(?:abrir? |open )?(minha lista|watchlist)[.!?]*$/.test(words)) {
    return {
      content: say("Sua seleção está aqui.", "Here are your saved titles."),
      to: "/watchlist",
    };
  }
  if (/\b(mostras?|matine|channels?|canais|diario|diary)\b/.test(words))
    return {
      content: say("Vamos à Matinê.", "Let’s open Matinee."),
      to: /diario|diary/.test(words)
        ? "/cinema?view=diary"
        : /channels?|canais/.test(words)
          ? "/cinema?view=channel"
          : "/cinema",
    };
  if (/\b(colecoes|collections?)\b/.test(words)) {
    return {
      content: say(
        "Escolha uma mostra da Matinê.",
        "Browse Matinée collections.",
      ),
      to: "/collections",
    };
  }
  if (/^(oi|ola|ajuda|help|hello|hi)[!.? ]*$/.test(words)) {
    return {
      content: say(
        "Me diga um gênero e quanto tempo você tem. Também encontro títulos e pessoas.",
        "Tell me a genre and how much time you have. I can also look for titles and people.",
      ),
    };
  }
  const q = text.replace(/^(?:buscar?|procure|encontre|find|search)\s+/i, "");
  const result = await apiClient.get<{
    items: (HomeMovie & { type?: string })[];
    intent?: {
      minutes: number;
      exclude: string[];
      language: string;
      audio: boolean;
      kind: string;
      sensitive: boolean;
    };
  }>("/discovery/session/", {
    q,
    clock: new Date().getHours() * 60 + new Date().getMinutes(),
  });
  const i = result.intent;
  const reason = i
    ? [
        i.kind === "episode" && say("Episódios", "Episodes"),
        i.minutes && i.minutes + " min",
        i.language &&
          (i.audio ? say("Áudio", "Audio") : "") +
            " " +
            i.language.toUpperCase(),
        i.exclude.length && say("Sem ", "Without ") + i.exclude.join(", "),
      ]
        .filter(Boolean)
        .join(" · ")
    : "";
  if (i?.sensitive)
    return {
      content: say(
        "O catálogo ainda não tem alertas verificados de violência. Não consigo garantir essa condição.",
        "No verified content warnings are available.",
      ),
    };
  if (!result.items.length)
    return {
      content: say(
        "Não achei uma combinação. Quer procurar no catálogo completo?",
        "No match. Search the full catalogue?",
      ),
      to: "/search?q=" + encodeURIComponent(q),
    };
  return {
    content: say(
      reason || "Separei estas opções do catálogo.",
      reason || "Here are my picks from the catalogue.",
    ),
    picks: result.items.map(({ title, hash, duration, type }) => ({
      type,
      title,
      hash,
      duration,
    })),
    to: "/pulso?q=" + encodeURIComponent(q),
  };
}
