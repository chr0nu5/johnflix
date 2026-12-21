import { useTranslation } from "react-i18next";

export function LoadMore({
  hasNextPage,
  isFetchingNextPage,
  onClick,
}: {
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  onClick: () => void;
}) {
  const { t } = useTranslation();

  if (!hasNextPage) {
    return null;
  }

  return (
    <div className="mt-10 flex justify-center">
      <button
        type="button"
        onClick={onClick}
        disabled={isFetchingNextPage}
        className="glass rounded-pill px-8 py-3 text-sm font-semibold text-text transition hover:border-primary hover:text-primary-hi disabled:opacity-60"
      >
        {isFetchingNextPage ? t("common.loading") : t("common.loadMore")}
      </button>
    </div>
  );
}
