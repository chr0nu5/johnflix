import { useQuery } from "@tanstack/react-query";
import {
  Drama,
  Ghost,
  Heart,
  Laugh,
  Rocket,
  Swords,
  Wand2,
  type LucideIcon,
} from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { apiClient } from "../lib/api";
import { normalizeList } from "../lib/utils";

interface GenreRow {
  hash: string;
  name: string;
}

/** Mood → candidate genre names (first that exists in this catalogue wins). */
const MOODS: { key: string; icon: LucideIcon; genres: string[] }[] = [
  { key: "laugh", icon: Laugh, genres: ["Comedy", "Comédia"] },
  { key: "thrill", icon: Ghost, genres: ["Horror", "Thriller", "Terror"] },
  { key: "action", icon: Swords, genres: ["Action", "Ação"] },
  { key: "love", icon: Heart, genres: ["Romance"] },
  { key: "wonder", icon: Rocket, genres: ["Science Fiction", "Sci-Fi", "Ficção científica"] },
  { key: "feels", icon: Drama, genres: ["Drama"] },
  { key: "magic", icon: Wand2, genres: ["Fantasy", "Animation", "Fantasia", "Animação"] },
];

/**
 * Mood pills that resolve to real genre filters. Resolution happens against
 * /genres/ so white-label catalogues with other genre sets degrade cleanly
 * (unresolvable moods simply do not render).
 */
export function MoodChips() {
  const { t } = useTranslation();
  const { data } = useQuery({
    queryKey: ["genres", "mood-chips"],
    queryFn: () => apiClient.get<unknown>("/genres/"),
    staleTime: 30 * 60 * 1000,
  });

  const genres = normalizeList<GenreRow>(data);
  if (!genres.length) return null;

  const byName = new Map(genres.map((g) => [g.name.toLowerCase(), g.hash]));
  const chips = MOODS.map((mood) => {
    const hash = mood.genres
      .map((name) => byName.get(name.toLowerCase()))
      .find(Boolean);
    return hash ? { ...mood, hash } : null;
  }).filter(Boolean) as ((typeof MOODS)[number] & { hash: string })[];

  if (!chips.length) return null;

  return (
    <ul className="no-scrollbar flex gap-2.5 overflow-x-auto">
      {chips.map((chip) => {
        const Icon = chip.icon;
        return (
          <li key={chip.key} className="shrink-0">
            <Link
              to={`/search?genre=${chip.hash}`}
              className="glass inline-flex items-center gap-2 rounded-pill px-4 py-2 text-sm font-medium text-text/90 transition hover:border-[var(--color-primary)] hover:text-text hover:shadow-glow"
            >
              <Icon size={15} className="text-primary-hi" aria-hidden="true" />
              {t(`home.moods.${chip.key}`)}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
