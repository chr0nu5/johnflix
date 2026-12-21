import { Link } from "react-router";
import { ArrowUpRight } from "lucide-react";
import { Art, useCopy, useCatalogLabel } from "./Lume";
import type { Library } from "../lib/experience";
import type { HomeMovie } from "../lib/types";

export function Portals({
  libraries,
  film,
  expanded = false,
}: {
  libraries: Library[];
  film?: HomeMovie;
  expanded?: boolean;
}) {
  const copy = useCopy();
  const label = useCatalogLabel();
  if (!libraries.length) return null;
  const panels = [
    ...(film
      ? [
          {
            name: copy("Filmes", "Movies"),
            hash: "",
            count: null,
            items: [film],
            cover: null,
          },
        ]
      : []),
    ...libraries,
  ];
  return (
    <nav
      className={expanded ? "portals enlarged" : "portals"}
      aria-label={copy("Bibliotecas", "Libraries")}
    >
      {panels.map((l, i) => {
        const art = l.items.find((x, j) => j > 0 && !!x.backdrop) ||
          l.items[0] || { cover: l.cover, hash: l.hash, title: l.name };
        return (
          <Link key={l.hash} to={l.hash ? `/content/${l.hash}` : "/movies"}>
            <Art item={art} />
            <small className="folio">
              {String(i + 1).padStart(2, "0")}{" "}
              {expanded &&
                l.count != null &&
                ` / ${l.count} ${copy("títulos", "titles")}`}
            </small>
            <strong>{label(l.name)}</strong>
            <ArrowUpRight size={22} />
          </Link>
        );
      })}
    </nav>
  );
}
