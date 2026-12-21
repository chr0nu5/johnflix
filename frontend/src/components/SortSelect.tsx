import { ArrowUpDown, Check } from "lucide-react";
import { DropdownMenu } from "radix-ui";
import { useTranslation } from "react-i18next";

export interface SortOption {
  value: string;
  /** i18n key under "sort." */
  labelKey: string;
}

/** Standard orderings shared by most listings (backend whitelists). */
export const SORT_PRESETS = {
  added: [
    { value: "-created_date", labelKey: "newest" },
    { value: "created_date", labelKey: "oldest" },
  ],
  title: [
    { value: "title", labelKey: "titleAz" },
    { value: "-title", labelKey: "titleZa" },
  ],
  name: [
    { value: "name", labelKey: "titleAz" },
    { value: "-name", labelKey: "titleZa" },
  ],
  release: [
    { value: "-date", labelKey: "releaseNew" },
    { value: "date", labelKey: "releaseOld" },
  ],
} as const;

/**
 * Glass pill sort selector used by every paginated listing.
 * Options are per-listing whitelists mirroring the backend's ?ordering=.
 */
export function SortSelect({
  value,
  options,
  onChange,
  className = "",
}: {
  value: string;
  options: SortOption[];
  onChange: (value: string) => void;
  className?: string;
}) {
  const { t } = useTranslation();
  const active = options.find((option) => option.value === value);

  return (
    <DropdownMenu.Root modal={false}>
      <DropdownMenu.Trigger asChild>
        <button
          type="button"
          aria-label={t("sort.label")}
          className={`glass inline-flex shrink-0 items-center gap-2 rounded-pill px-4 py-2 text-[13px] font-medium text-text-muted transition hover:border-primary hover:text-text data-[state=open]:border-primary data-[state=open]:text-text ${className}`}
        >
          <ArrowUpDown size={14} aria-hidden="true" className="text-primary-hi" />
          <span className="hidden sm:inline">{t("sort.label")}:</span>
          <span className="max-w-40 truncate text-text">
            {active ? t(`sort.${active.labelKey}`) : t("sort.label")}
          </span>
        </button>
      </DropdownMenu.Trigger>
      <DropdownMenu.Portal>
        <DropdownMenu.Content
          align="end"
          sideOffset={8}
          className="glass z-50 min-w-52 rounded-card border border-border bg-surface-glass p-1.5 shadow-card backdrop-blur-xl"
        >
          {options.map((option) => {
            const selected = option.value === value;
            return (
              <DropdownMenu.Item
                key={option.value}
                onSelect={() => onChange(option.value)}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2 text-sm outline-none transition data-[highlighted]:bg-white/10 ${
                  selected ? "text-primary-hi" : "text-text"
                }`}
              >
                {t(`sort.${option.labelKey}`)}
                {selected ? <Check size={14} aria-hidden="true" /> : null}
              </DropdownMenu.Item>
            );
          })}
        </DropdownMenu.Content>
      </DropdownMenu.Portal>
    </DropdownMenu.Root>
  );
}

/** Heading row combining the page title with right-aligned toolbar items. */
export function ListToolbar({
  title,
  children,
}: {
  title: string;
  children?: React.ReactNode;
}) {
  return (
    <header className="index-heading mb-10 flex flex-wrap items-center justify-between gap-4">
      <h1 className="font-display text-4xl font-bold tracking-tight md:text-6xl">
        {title}
      </h1>
      {children ? (
        <div className="flex flex-wrap items-center gap-2.5">{children}</div>
      ) : null}
    </header>
  );
}
