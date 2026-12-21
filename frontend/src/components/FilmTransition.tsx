import { useEffect, useRef, type ReactNode, type MouseEvent } from "react";
import { useLocation } from "react-router";

/** Keep the originating frame long enough to cross a lazy route boundary.
 * Navigation never waits for the animation or for the detail request. */
export function FilmTransition({ children }: { children: ReactNode }) {
  const location = useLocation();
  const active = useRef<{
    image: HTMLImageElement;
    path: string;
    timer: number;
  } | null>(null);
  function clear() {
    if (!active.current) return;
    window.clearTimeout(active.current.timer);
    active.current.image.remove();
    active.current = null;
  }
  useEffect(() => clear, []);
  useEffect(() => {
    if (active.current && active.current.path !== location.pathname) clear();
  }, [location.pathname]);
  function follow(event: MouseEvent<HTMLDivElement>) {
    if (
      event.button !== 0 ||
      event.ctrlKey ||
      event.shiftKey ||
      event.metaKey ||
      event.altKey ||
      !(event.target instanceof Element)
    )
      return;
    const link = event.target.closest<HTMLAnchorElement>('a[href^="/filme/"]');
    if (
      !link ||
      link.pathname === location.pathname ||
      matchMedia("(prefers-reduced-motion:reduce)").matches
    )
      return;
    const source = link.closest("article, .premiere, li")?.querySelector("img");
    if (!source?.naturalWidth || !source.animate) return;
    clear();
    const { left, top, width, height } = source.getBoundingClientRect();
    const image = new Image();
    image.src = source.currentSrc;
    image.alt = "";
    Object.assign(image.style, {
      position: "fixed",
      pointerEvents: "none",
      objectFit: "cover",
      zIndex: 39,
      left: left + "px",
      top: top + "px",
      width: width + "px",
      height: height + "px",
      borderRadius: "6px",
    });
    document.body.append(image);
    const timer = window.setTimeout(clear, 1050);
    active.current = { image, path: link.pathname, timer };
    const reveal = () => {
      if (active.current?.image !== image) return;
      const target = document.querySelector(".film-print");
      if (!target) {
        requestAnimationFrame(reveal);
        return;
      }
      const to = target.getBoundingClientRect();
      const destination = {
        left: to.left + "px",
        top: to.top + "px",
        width: to.width + "px",
        height: to.height + "px",
      };
      const effect = image.animate(
        [
          { opacity: 1 },
          { ...destination, opacity: 1, offset: 0.74 },
          { ...destination, opacity: 0 },
        ],
        { duration: 640, easing: "cubic-bezier(.23,.74,.21,1)", fill: "both" },
      );
      effect.onfinish = () => {
        if (active.current?.image === image) clear();
      };
    };
    requestAnimationFrame(reveal);
  }
  return (
    <div className="flex-1" onClickCapture={follow}>
      {children}
    </div>
  );
}
