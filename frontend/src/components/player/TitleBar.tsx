import { ArrowLeft } from "lucide-react";
import { motion } from "motion/react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import {
  episodeCode,
  PlayerContent,
  seasonNumberOf,
} from "../../hooks/useMediaContent";
import { yearOf } from "./format";

interface TitleBarProps {
  visible: boolean;
  content: PlayerContent;
}

/** Top scrim with back button, display title and episode badge. */
export function TitleBar({ visible, content }: TitleBarProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();

  let main: string;
  let sub: string | null = null;
  let badge: string | null = null;

  /* Contextual back, never history.back(): hopping player -> player would
   * otherwise "return" to another video. Episodes go to their series page,
   * movies to the home shelves — always a browsing surface. */
  let backTo = "/";
  if (content.type === "episode") {
    const episode = content.data;
    main = episode.media_info?.name || episode.media_info?.title || episode.title;
    sub = episode.title;
    badge = episodeCode(seasonNumberOf(episode), episode.number);
    const mediaHash = episode.media_info?.hash;
    if (mediaHash) backTo = `/media/${mediaHash}`;
  } else {
    main = content.data.title;
    sub = yearOf(content.data.date);
  }

  return (
    <motion.div
      className="screen-title absolute inset-x-0 top-0 z-30"
      initial={false}
      animate={{ opacity: visible ? 1 : 0, y: visible ? 0 : -16 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      style={{ pointerEvents: visible ? "auto" : "none" }}
      aria-hidden={!visible}
    >
      <div className="flex items-center gap-3 bg-gradient-to-b from-black/85 via-black/40 to-transparent px-3 pt-3 pb-14 md:px-6 md:pt-5">
        <button
          type="button"
          onClick={() => navigate(backTo)}
          aria-label={t("common.back")}
          title={t("common.back")}
          className="glass shrink-0 rounded-pill p-2.5 text-text transition-all duration-200 hover:scale-105 hover:text-primary-hi"
        >
          <ArrowLeft size={18} aria-hidden="true" />
        </button>
        <div className="min-w-0">
          <h1 className="truncate font-display text-base font-semibold tracking-tight text-white md:text-lg">
            {main}
          </h1>
          {(badge || sub) && (
            <p className="mt-0.5 flex items-center gap-2 text-xs text-text-muted">
              {badge && (
                <span className="bg-aurora shadow-glow rounded-pill px-2 py-0.5 text-[10px] font-bold tracking-wider text-white">
                  {badge}
                </span>
              )}
              {sub && <span className="truncate">{sub}</span>}
            </p>
          )}
        </div>
      </div>
    </motion.div>
  );
}
