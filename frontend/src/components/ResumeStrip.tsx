import { ChevronLeft, ChevronRight, Play } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";
import type { HomeMovie } from "../lib/types";
import { playTarget, progressPercent } from "../lib/utils";
import { Art, useCopy } from "./Lume";

export function ResumeStrip({ items }: { items: HomeMovie[] }) {
  const { t } = useTranslation();
  const copy = useCopy();
  const [selected, select] = useState(0);
  if (!items.length) return null;
  const index = selected % items.length;
  const item = items[index];
  const minutesLeft = item.duration
    ? Math.max(1, Math.round((item.duration - (item.progress?.time ?? 0)) / 60))
    : null;
  return (
    <section className="ticket">
      <Link
        key={item.hash}
        to={playTarget(item)}
        className="stub"
        title={item.title}
      >
        <Art item={item} />
        <span>
          <Play size={16} fill="currentColor" />
        </span>
        <div aria-live="polite">
          <small className="folio">{t("home.jumpBackIn")}</small>
          <strong>{item.title}</strong>
          <div className="ticket-time">
            <i>
              <b
                style={{
                  width: `${item.duration ? Math.min(100, (100 * (item.progress?.time ?? 0)) / item.duration) : progressPercent(item)}%`,
                }}
              />
            </i>
            {minutesLeft !== null &&
              t("home.minutesLeft", { count: minutesLeft })}
          </div>
        </div>
      </Link>
      {items.length > 1 && (
        <div className="ticket-nav">
          <button
            aria-label={copy("Retomada anterior", "Previous in progress")}
            onClick={() => select((index + items.length - 1) % items.length)}
          >
            <ChevronLeft size={16} />
          </button>
          <span>
            {index + 1}/{items.length}
          </span>
          <button
            aria-label={copy("Próxima retomada", "Next in progress")}
            onClick={() => select((index + 1) % items.length)}
          >
            <ChevronRight size={16} />
          </button>
        </div>
      )}
    </section>
  );
}
