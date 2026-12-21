import { ArrowRight } from "lucide-react";
import { Art, Title } from "./Lume";
import { Link } from "react-router";
import { useTranslation } from "react-i18next";

import type { HomeMovie } from "../lib/types";

import { yearOf } from "../lib/utils";

export function BillboardRail({
  title,
  items,
  seeAllTo,
  total,
}: {
  title: string;
  items: HomeMovie[];
  seeAllTo?: string;
  total?: number;
}) {
  const { t } = useTranslation();
  const sinceYear = items.reduce<string | null>((earliest, item) => {
    const year = yearOf(item.date);
    if (!year) return earliest;
    return earliest === null || year < earliest ? year : earliest;
  }, null);

  if (!items.length) return null;
  return (
    <section className="retrospective">
      <Link to={seeAllTo ?? `/filme/${items[0].hash}`}>
        <div>
          <small className="folio">{t("home.collectionKicker")}</small>
          <h2>
            <Title title={title} />
          </h2>
          <p>
            {t("home.collectionCount", { count: total ?? items.length })}
            {sinceYear
              ? ` · ${t("home.collectionSince", { year: sinceYear })}`
              : ""}
          </p>
          <span className="jf-link">
            {t("home.collectionOpen")} <ArrowRight size={17} />
          </span>
        </div>
        <div className="montage">
          {items.slice(0, 5).map((item, i) => (
            <figure key={item.hash}>
              <Art item={item} />
              <figcaption>{String(i + 1).padStart(2, "0")}</figcaption>
            </figure>
          ))}
        </div>
      </Link>
    </section>
  );
}
