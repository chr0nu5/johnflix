import { Bookmark, Compass, House, Search, User } from "lucide-react";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router";

const TABS = [
  { to: "/", key: "nav.home", icon: House, end: true },
  { to: "/explore", key: "nav.explore", icon: Compass, end: false },
  { to: "/search", key: "nav.search", icon: Search, end: false },
  { to: "/watchlist", key: "nav.watchlist", icon: Bookmark, end: false },
  { to: "/profile", key: "nav.profile", icon: User, end: false },
] as const;

/** Persistent shortcuts for narrow screens. */
export function BottomTabBar() {
  const { t } = useTranslation();

  return (
    <nav
      className="dock glass fixed inset-x-0 bottom-0 z-40 border-x-0 border-b-0 pb-[env(safe-area-inset-bottom)] lg:hidden"
      aria-label={t("nav.menu")}
    >
      <ul className="flex items-stretch justify-around">
        {TABS.map(({ to, key, icon: Icon, end }) => (
          <li key={to} className="flex-1">
            <NavLink
              to={to}
              end={end}
              className={({ isActive }) =>
                `flex flex-col items-center gap-0.5 py-2 text-[10px] font-medium transition ${
                  isActive ? "text-primary-hi" : "text-text-muted"
                }`
              }
            >
              <Icon size={20} aria-hidden="true" />
              {t(key)}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );
}
