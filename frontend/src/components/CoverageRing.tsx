import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { HomeCoverage } from "../lib/types";

/**
 * Exploration meter: aurora ring with the explored % at the centre.
 * Links to /explore — the whole point is inviting the next discovery.
 */
export function CoverageRing({
  coverage,
  size = 88,
}: {
  coverage: HomeCoverage;
  size?: number;
}) {
  const { t } = useTranslation();
  const pct = Math.max(0, Math.min(100, coverage.overall?.pct ?? 0));
  const stroke = 7;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const filled = (pct / 100) * circumference;

  return (
    <Link
      to="/explore"
      className="group flex items-center gap-4 outline-none"
      title={t("home.coverageHint")}
    >
      <svg
        width={size}
        height={size}
        viewBox={`0 0 ${size} ${size}`}
        role="img"
        aria-label={t("home.coverageLabel", { pct: pct.toFixed(1) })}
        className="-rotate-90 transition group-hover:drop-shadow-[0_0_18px_rgb(124_108_255/0.45)]"
      >
        <defs>
          <linearGradient id="nova-ring" x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor="var(--color-primary)" />
            <stop offset="55%" stopColor="var(--color-accent)" />
            <stop offset="100%" stopColor="var(--color-aurora-2)" />
          </linearGradient>
        </defs>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="rgb(148 163 224 / 0.14)"
          strokeWidth={stroke}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="url(#nova-ring)"
          strokeWidth={stroke}
          strokeLinecap="round"
          strokeDasharray={`${filled} ${circumference - filled}`}
        />
        <text
          x="50%"
          y="50%"
          transform={`rotate(90 ${size / 2} ${size / 2})`}
          textAnchor="middle"
          dominantBaseline="central"
          className="fill-[var(--color-text)] font-display"
          style={{ fontSize: size * 0.22, fontWeight: 700 }}
        >
          {pct < 10 ? pct.toFixed(1) : Math.round(pct)}%
        </text>
      </svg>

      <div>
        <p className="font-display text-base font-semibold">
          {t("home.coverageTitle")}
        </p>
        <p className="max-w-[220px] text-sm text-text-muted">
          {t("home.coverageSubtitle", {
            seen: coverage.overall?.seen ?? 0,
            total: coverage.overall?.total ?? 0,
          })}
        </p>
      </div>
    </Link>
  );
}
