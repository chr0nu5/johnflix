import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  Bookmark,
  Camera,
  Clapperboard,
  Compass,
  GalleryHorizontalEnd,
  House,
  Ticket,
  Layers,
  ListVideo,
  Lock,
  LogOut,
  Search,
  UserRound,
  PanelsTopLeft,
  X,
} from "lucide-react";
import { Dialog } from "radix-ui";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, NavLink, useLocation, useNavigate } from "react-router";
import { apiClient } from "../lib/api";
import { isHiddenMode, isSuperuser } from "../lib/hidden";
import type { ContentMenuItem } from "../lib/types";
import { BrandLogo } from "./BrandLogo";
import { Iris, useCopy } from "./Lume";

export function Header() {
  const { t } = useTranslation();
  const copy = useCopy();
  const cache = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [open, setOpen] = useState(false);
  const hidden = isHiddenMode();
  const studio = copy("Estúdio", "Studio");
  const { data: menuItems } = useQuery<ContentMenuItem[]>({
    queryKey: ["contents-menu", hidden],
    queryFn: () => apiClient.get<ContentMenuItem[]>("/contents/menu/"),
    staleTime: 300_000,
  });
  useEffect(() => setOpen(false), [location]);
  const logout = () => {
    apiClient.logout();
    cache.clear();
    document.documentElement.removeAttribute("data-mode");
    for (const key of [
      "astra_messages",
      "astra_conversation_id",
      "is_superuser",
      "hidden",
    ])
      localStorage.removeItem(key);
    navigate("/login");
  };
  const links = [
    { to: "/", label: t("nav.home"), icon: House },
    { to: "/cinema", label: copy("Matinê", "Matinee"), icon: Ticket },
    { to: "/explore", label: t("nav.explore"), icon: Compass },
    { to: "/movies", label: t("nav.movies"), icon: Clapperboard },
    {
      to: "/collections",
      label: t("nav.collections"),
      icon: GalleryHorizontalEnd,
    },
    { to: "/watchlist", label: t("nav.watchlist"), icon: Bookmark },
    { to: "/my-playlists", label: t("nav.myPlaylists"), icon: ListVideo },
    ...(hidden
      ? [{ to: "/photos", label: t("nav.photos"), icon: Camera }]
      : []),
  ];
  const search = () => window.dispatchEvent(new Event("nova:open-palette"));
  return (
    <>
      <aside className="spine">
        <Dialog.Root open={open} onOpenChange={setOpen}>
          <Dialog.Trigger className="index-button" aria-label={t("nav.menu")}>
            <i />
            <i />
          </Dialog.Trigger>
          <Dialog.Portal>
            <Dialog.Overlay className="index-shade" />
            <Dialog.Content
              className="index-sheet"
              aria-describedby={undefined}
            >
              <Dialog.Title className="sr-only">{t("nav.menu")}</Dialog.Title>
              <div className="flex items-center justify-between">
                <BrandLogo size={26} />
                <Dialog.Close
                  className="jf-round"
                  aria-label={copy("Fechar", "Close")}
                >
                  <X size={17} />
                </Dialog.Close>
              </div>
              <nav
                onClick={(event) => {
                  if ((event.target as Element).closest("a")) setOpen(false);
                }}
              >
                {links.map(({ to, label }, i) => (
                  <NavLink key={to} to={to}>
                    <small>0{i + 1}</small>
                    {label}
                    <ArrowUpRight />
                  </NavLink>
                ))}
                <h2 className="folio">{t("nav.libraries")}</h2>
                <div className="index-libraries">
                  <Link to="/contents/all">
                    <Layers size={17} />
                    {t("nav.allContents")}
                  </Link>
                  {!hidden &&
                    menuItems?.map((item) => (
                      <Link key={item.hash} to={`/content/${item.hash}`}>
                        {item.name}
                      </Link>
                    ))}
                  <Link to="/genres">{t("nav.genres")}</Link>
                  <Link to="/tags">{t("nav.tags")}</Link>
                  <Link to="/search">{t("nav.search")}</Link>
                  <Link to="/pulso">Astra</Link>
                </div>
                <div className="index-account">
                  <Link to="/profile">
                    <UserRound />
                    {t("nav.profile")}
                  </Link>
                  {isSuperuser() && (
                    <Link to="/studio">
                      <PanelsTopLeft />
                      {studio}
                    </Link>
                  )}
                  <button onClick={logout}>
                    <LogOut />
                    {t("nav.logout")}
                  </button>
                </div>
              </nav>
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>
        <nav aria-label={t("nav.menu")}>
          {links.map(({ to, label, icon: Icon }) => (
            <NavLink key={to} to={to} aria-label={label}>
              <Icon />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div>
          {isSuperuser() && (
            <NavLink to="/studio" aria-label={studio}>
              <PanelsTopLeft />
              <span>{studio}</span>
            </NavLink>
          )}
          <NavLink
            className="portrait"
            to="/profile"
            aria-label={t("nav.profile")}
          >
            <UserRound />
            <span>{t("nav.profile")}</span>
          </NavLink>
        </div>
      </aside>
      <header className="mast">
        <Link to="/" aria-label={t("nav.home")}>
          <BrandLogo size={27} />
        </Link>
        <div className="mast-categories">
          <NavLink to="/movies">{t("nav.movies")}</NavLink>
          <NavLink to="/contents/all">{t("nav.libraries")}</NavLink>
          <NavLink to="/collections">{t("nav.collections")}</NavLink>
        </div>
        <div className="mast-tools">
          {hidden && (
            <span title={t("common.restricted")}>
              <Lock size={16} />
            </span>
          )}
          <button onClick={search} aria-label={t("nav.search")}>
            <Search size={18} />
            <span>{t("nav.search")}</span>
            <kbd>
              {/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl"} K
            </kbd>
          </button>
          <Link to="/pulso">
            <Iris />
            Astra
          </Link>
        </div>
      </header>
    </>
  );
}
