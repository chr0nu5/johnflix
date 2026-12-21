import { FilmTransition } from "./FilmTransition";
import { useLayoutEffect } from "react";
import { motion, useReducedMotion } from "motion/react";
import { Outlet, useLocation } from "react-router";

import { BottomTabBar } from "./BottomTabBar";
import { Footer } from "./Footer";
import { Header } from "./Header";

export function AppLayout() {
  const location = useLocation();
  const reduced = useReducedMotion();
  useLayoutEffect(() => {
    window.scrollTo(0, 0);
  }, [location.pathname]);

  return (
    <div
      className="cinema flex min-h-dvh flex-col"
      data-page={location.pathname.split("/")[1] || "home"}
    >
      <Header />
      <FilmTransition>
        <main>
          <motion.div
            key={location.pathname}
            initial={reduced ? false : { opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
          >
            <Outlet />
          </motion.div>
        </main>
      </FilmTransition>
      <Footer />
      <BottomTabBar />
    </div>
  );
}
