import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Iris } from "../components/Lume";
import { Page } from "../components/PageStates";

export default function NotFound() {
  const { t } = useTranslation();

  return (
    <Page>
      <div className="flex flex-col items-center gap-5 py-20 text-center">
        <Iris/>
        <h1 className="jf-display">
          {t("notFoundPage.title")}
        </h1>
        <p className="text-text-muted">{t("notFoundPage.message")}</p>
        <Link
          to="/"
          className="bg-aurora rounded-pill px-7 py-2.5 text-sm font-semibold text-white transition hover:shadow-glow"
        >
          {t("notFoundPage.backHome")}
        </Link>
      </div>
    </Page>
  );
}
