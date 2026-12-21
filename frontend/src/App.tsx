import { lazy, Suspense, useEffect } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router";

import { AppLayout } from "./components/AppLayout";
import { AstraAgent } from "./components/AstraAgent";
import { CommandPalette } from "./components/CommandPalette";
import { PiPProvider } from "./components/pip/PiPProvider";
import { PiPWindow } from "./components/pip/PiPWindow";
import { RequireAuth, RequireSuperuser } from "./components/guards";
import { applyModeAttribute, useHiddenModeListener } from "./lib/hidden";
const AllContentMedia = lazy(() => import("./pages/AllContentMedia"));
const AllContents = lazy(() => import("./pages/AllContents"));
const BrowseRail = lazy(() => import("./pages/BrowseRail"));
const Collections = lazy(() => import("./pages/Collections"));
const ContentDetail = lazy(() => import("./pages/ContentDetail"));
const Contents = lazy(() => import("./pages/Contents"));
const Explore = lazy(() => import("./pages/Explore"));
const Genres = lazy(() => import("./pages/Genres"));
const Pulso = lazy(() => import("./pages/Pulso"));
const Film = lazy(() => import("./pages/Film"));
const Cinema = lazy(() => import("./pages/Cinema"));
const Studio = lazy(() => import("./pages/Studio"));
const Home = lazy(() => import("./pages/Home"));
const Login = lazy(() => import("./pages/Login"));
const MediaDetail = lazy(() => import("./pages/MediaDetail"));
const Movies = lazy(() => import("./pages/Movies"));
const MyPlaylists = lazy(() => import("./pages/MyPlaylists"));
const NotFound = lazy(() => import("./pages/NotFound"));
const PhotoGalleryDetail = lazy(() => import("./pages/PhotoGalleryDetail"));
const Photos = lazy(() => import("./pages/Photos"));
const Screening = lazy(() => import("./pages/Screening"));
const Profile = lazy(() => import("./pages/Profile"));
const Search = lazy(() => import("./pages/Search"));
const Tags = lazy(() => import("./pages/Tags"));
const Watchlist = lazy(() => import("./pages/Watchlist"));

/** Global overlays: agent chat, ⌘K palette and the floating PiP window.
 * Mounted above the routes so they survive navigation; hidden on /login. */
function GlobalOverlays() {
  const location = useLocation();
  if (location.pathname === "/login") return null;
  return (
    <>
      <CommandPalette />
      <AstraAgent />
      <PiPWindow />
    </>
  );
}

export default function App() {
  /* Global "hidden"/"normal" + Enter toggle (superuser only). */
  useHiddenModeListener();

  useEffect(() => {
    applyModeAttribute();
  }, []);

  return (
    <BrowserRouter>
      <PiPProvider>
        <GlobalOverlays />
        <Suspense fallback={<div className="jf-load" role="progressbar" />}>
          <Routes>
            <Route path="/login" element={<Login />} />

            {/* Player runs full-screen, outside the app shell. */}
            <Route
              path="/player/:hash"
              element={
                <RequireAuth>
                  <Screening />
                </RequireAuth>
              }
            />

            <Route
              element={
                <RequireAuth>
                  <AppLayout />
                </RequireAuth>
              }
            >
              <Route path="/" element={<Home />} />
              <Route path="/cinema" element={<Cinema />} />
              <Route path="/pulso" element={<Pulso />} />
              <Route path="/filme/:hash" element={<Film />} />
              <Route
                path="/studio/:hash?"
                element={
                  <RequireSuperuser>
                    <Studio />
                  </RequireSuperuser>
                }
              />
              <Route path="/home" element={<Home />} />
              <Route path="/movies" element={<Movies />} />
              <Route path="/contents" element={<Contents />} />
              <Route path="/contents/all" element={<AllContents />} />
              <Route path="/content/:hash" element={<ContentDetail />} />
              <Route
                path="/content/:hash/media"
                element={<AllContentMedia />}
              />
              <Route path="/media/:hash" element={<MediaDetail />} />
              <Route path="/series/:hash" element={<MediaDetail />} />
              <Route path="/genres" element={<Genres />} />
              <Route path="/tags" element={<Tags />} />
              <Route path="/search" element={<Search />} />
              <Route path="/explore" element={<Explore />} />
              <Route path="/browse/:railId" element={<BrowseRail />} />
              <Route path="/collections" element={<Collections />} />
              <Route path="/profile" element={<Profile />} />
              <Route path="/watchlist" element={<Watchlist />} />
              <Route path="/my-playlists" element={<MyPlaylists />} />
              <Route
                path="/photos"
                element={
                  <RequireSuperuser>
                    <Photos />
                  </RequireSuperuser>
                }
              />
              <Route
                path="/photos/:galleryId"
                element={
                  <RequireSuperuser>
                    <PhotoGalleryDetail />
                  </RequireSuperuser>
                }
              />
              <Route path="*" element={<NotFound />} />
            </Route>
          </Routes>
        </Suspense>
      </PiPProvider>
    </BrowserRouter>
  );
}
