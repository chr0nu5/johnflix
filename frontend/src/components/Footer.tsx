import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { useSiteConfig } from "../lib/config";
import { isHiddenMode } from "../lib/hidden";
import { BrandLogo } from "./BrandLogo";

export function Footer() {
  const { t } = useTranslation();
  const { config } = useSiteConfig();
  const hidden = isHiddenMode();

  return (
    <footer className="mt-auto border-t border-border bg-bg-elevated/60">
      <div className="flex w-full flex-col gap-6 px-[3vw] py-10 md:flex-row md:items-center md:justify-between">
        <div className="flex flex-col gap-2">
          <BrandLogo size={22} />
          {config.brand.tagline ? (
            <p className="text-sm text-text-muted">{config.brand.tagline}</p>
          ) : null}
        </div>

        <nav
          className="flex flex-wrap gap-x-6 gap-y-2 text-sm text-text-muted"
          aria-label={t("nav.menu")}
        >
          <Link to="/genres" className="transition hover:text-text">
            {t("nav.genres")}
          </Link>
          <Link to="/tags" className="transition hover:text-text">
            {t("nav.tags")}
          </Link>
          {!hidden ? (
            <Link to="/contents/all" className="transition hover:text-text">
              {t("nav.allContents")}
            </Link>
          ) : null}
          <Link to="/explore" className="transition hover:text-text">
            {t("nav.explore")}
          </Link>
        </nav>

        <p className="text-xs text-text-muted">
          © {new Date().getFullYear()} {config.brand.name}.{" "}
          {t("footer.rights")}
        </p>
      </div>
    </footer>
  );
}
