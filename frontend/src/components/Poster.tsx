import { useState } from "react";
import type { HomeMovie } from "../lib/types";

/** Some older imports have a landscape frame instead of a poster.
 * Use the available key art for those imports, with a typeset title. */
export function Poster({
  item,
  eager = false,
  caption = true,
}: {
  item: HomeMovie;
  eager?: boolean;
  caption?: boolean;
}) {
  const [landscape, setLandscape] = useState(!item.cover);
  const [failed, setFailed] = useState(false);
  const art = landscape && item.backdrop ? item.backdrop : item.cover;
  const name = item.title || item.name;
  return (
    <div className="poster-art" data-landscape={landscape}>
      {!failed && art && (
        <img
          src={art}
          loading={eager ? "eager" : "lazy"}
          alt=""
          draggable={false}
          onLoad={(e) => {
            if (e.currentTarget.naturalWidth > e.currentTarget.naturalHeight)
              setLandscape(true);
          }}
          onError={() => {
            if (!landscape && item.backdrop && art !== item.backdrop)
              setLandscape(true);
            else setFailed(true);
          }}
        />
      )}
      {caption && (landscape || failed) && (
        <span aria-hidden="true">{name}</span>
      )}
    </div>
  );
}
