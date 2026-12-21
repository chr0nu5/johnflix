import { useCopy } from "../components/Lume";
import { Play, RefreshCw, RotateCcw, RotateCw } from "lucide-react";
import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import {
  PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";
import { useQuality } from "../hooks/useQuality";
import { Link, useLocation, useNavigate, useParams } from "react-router";

import { usePiP } from "../components/pip/PiPProvider";
import { ControlsBar } from "../components/player/ControlsBar";
import { ExitModal } from "../components/player/ExitModal";
import { clamp, PLAYBACK_SPEEDS, yearOf } from "../components/player/format";
import { NextUpCard } from "../components/player/NextUpCard";
import { OffsetTuner } from "../components/player/OffsetTuner";
import { PauseOverlay } from "../components/player/PauseOverlay";
import { SubtitleOverlay } from "../components/player/SubtitleOverlay";
import { TitleBar } from "../components/player/TitleBar";
import { XRayPanel } from "../components/player/XRayPanel";
import { useAiSubtitles } from "../hooks/useAiSubtitles";
import {
  HeartbeatContextData,
  useAstraHeartbeat,
} from "../hooks/useAstraHeartbeat";
import { useControlsVisibility } from "../hooks/useControlsVisibility";
import { useExternalAudio } from "../hooks/useExternalAudio";
import { useHls } from "../hooks/useHls";
import { episodeCode, useMediaContent } from "../hooks/useMediaContent";
import { useNextUp } from "../hooks/useNextUp";
import { usePlayerShortcuts } from "../hooks/usePlayerShortcuts";
import { useProgressSave } from "../hooks/useProgressSave";
import { findCue, useSubtitles } from "../hooks/useSubtitles";
import { useSiteConfig } from "../lib/config";
import { usePlayerSettings } from "../lib/store";

/** Fade duration for the pause overlays before playback resumes (legacy). */
const RESUME_FADE_MS = 700;
const DOUBLE_TAP_MS = 320;
const MAX_BUFFERING_MS = 20_000;

/**
 * NOVA cinematic player — full parity with the legacy JohnFLIX player
 * (custom controls, subtitles + admin tuner, AI subtitles, multi-audio,
 * next-up, X-Ray, shortcuts, progress + heartbeat) on the aurora identity.
 */
export default function Player() {
  const { hash } = useParams<{ hash: string }>();
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { state, search } = useLocation();
  const at = new URLSearchParams(search).get("at");
  const scheduled = Array.isArray(state?.queue);
  const surface = state?.surface || "other";
  const { config } = useSiteConfig();
  const reduceMotion = useReducedMotion();

  const containerRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const audioRef = useRef<HTMLAudioElement>(null);

  /* ---- content + admin ---- */
  const { content, movie, episode, failed, isAdmin } = useMediaContent(
    hash,
    config.brand.name,
    state?.kind,
  );

  /* ---- persisted settings (legacy player_* keys) ---- */
  const {
    volume,
    playbackRate,
    objectFit,
    setVolume,
    setPlaybackRate,
    setObjectFit,
  } = usePlayerSettings();
  const previousVolumeRef = useRef(1);

  /* ---- playback state ---- */
  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [bufferedPct, setBufferedPct] = useState(0);
  const [isFullscreen, setIsFullscreen] = useState(false);
  const [isBuffering, setIsBuffering] = useState(false);
  const [stallError, setStallError] = useState(false);
  const [showExit, setShowExit] = useState(false);
  const [showRecommendations, setShowRecommendations] = useState(false);
  const [resuming, setResuming] = useState(false);
  const [subtitleText, setSubtitleText] = useState("");
  const [seekFlash, setSeekFlash] = useState<{
    dir: "back" | "fwd";
    id: number;
  } | null>(null);

  const showRecRef = useRef(false);
  showRecRef.current = showRecommendations;

  const copy = useCopy();
  /* ---- subtitles (standard + AI) ---- */
  const subs = useSubtitles(content?.data.subtitle ?? null, hash);
  const {
    cues: subCues,
    enabled: subsEnabled,
    offset: subOffset,
    tunerOpen,
    hasSubtitle,
    toggle: toggleSubtitles,
    enable: enableSubtitles,
    disable: disableSubtitles,
    adjustOffset,
    resetOffset,
    setTunerOpen,
  } = subs;

  const {
    cues: aiCues,
    enabled: aiEnabled,
    status: aiStatus,
    toggle: toggleAi,
    language: aiLanguage,
    enableWithLanguage,
    plan: subtitlePlan,
    confirm: confirmSubtitles,
  } = useAiSubtitles({ content, isAdmin, onEnabled: disableSubtitles });

  /* ---- external multi-audio ---- */
  const audio = useExternalAudio({
    videoRef,
    audioRef,
    tracks: content?.data.audio_tracks ?? [],
    volume,
    playbackRate,
    contentKey: hash,
  });

  /* ---- source / HLS quality ladder ---- */
  const {
    levels,
    selectedLevel,
    setLevel,
    error: hlsPlaybackError,
    retry: retryPlayback,
  } = useHls(videoRef, content?.data.media);
  const playbackError = hlsPlaybackError ?? (stallError ? "network" : null);

  useEffect(() => {
    if (playbackError) setIsBuffering(false);
  }, [playbackError]);

  useEffect(() => {
    if (!isBuffering) return;

    const clearIfPlaybackRecovered = () => {
      const video = videoRef.current;
      if (
        !video ||
        video.paused ||
        video.ended ||
        video.readyState >= HTMLMediaElement.HAVE_FUTURE_DATA
      ) {
        setIsBuffering(false);
      }
    };

    clearIfPlaybackRecovered();
    const recoveryCheck = window.setInterval(clearIfPlaybackRecovered, 500);
    const stallTimeout = window.setTimeout(() => {
      const video = videoRef.current;
      if (
        video &&
        !video.paused &&
        !video.ended &&
        video.readyState < HTMLMediaElement.HAVE_FUTURE_DATA
      ) {
        setStallError(true);
      }
      setIsBuffering(false);
    }, MAX_BUFFERING_MS);

    return () => {
      window.clearInterval(recoveryCheck);
      window.clearTimeout(stallTimeout);
    };
  }, [isBuffering]);

  const markBuffering = useCallback(() => {
    const video = videoRef.current;
    if (
      video &&
      !video.paused &&
      !video.ended &&
      video.readyState < HTMLMediaElement.HAVE_FUTURE_DATA
    ) {
      setIsBuffering(true);
    }
  }, []);

  const clearBuffering = useCallback(() => {
    setIsBuffering(false);
    setStallError(false);
  }, []);

  const retryMedia = useCallback(() => {
    clearBuffering();
    retryPlayback();
  }, [clearBuffering, retryPlayback]);

  /* ---- chrome visibility ---- */
  const controls = useControlsVisibility(isPlaying);

  /* ---- next-up (episodes + playlist movies) ---- */
  const nextUp = useNextUp({ movie, episode, hash });

  /* ---- progress persistence ---- */
  useQuality(videoRef, content?.data.hash, surface);
  useProgressSave(videoRef, content?.data.hash);

  /* ---- Astra heartbeat (15s) ---- */
  const heartbeatExtras = useRef<HeartbeatContextData>({
    has_next_episode: false,
    has_next_movie: false,
    show_recommendations: false,
  });
  heartbeatExtras.current = {
    has_next_episode: !!episode?.next_episode,
    has_next_movie: !!movie?.next_movie,
    show_recommendations: showRecommendations,
  };
  useAstraHeartbeat({ videoRef, content, extrasRef: heartbeatExtras });

  /* ---- in-app PiP ---- */
  const {
    pipMovie,
    activate: activatePiP,
    deactivate: deactivatePiP,
  } = usePiP();
  const pipStateRef = useRef(pipMovie);
  pipStateRef.current = pipMovie;

  const sendToPiP = useCallback(() => {
    const video = videoRef.current;
    if (!video || !content || content.type !== "movie") return;
    const data = content.data;
    video.pause();
    activatePiP({
      hash: data.hash,
      title: data.title,
      cover: data.cover,
      backdrop: data.backdrop,
      media: data.media,
      currentTime: video.currentTime,
      duration: video.duration || 0,
      isPlaying: true,
      volume: video.volume,
      playbackRate: video.playbackRate,
    });
    navigate("/");
  }, [activatePiP, content, navigate]);

  /* ---- per-content reset ---- */
  useEffect(() => {
    setIsPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    setBufferedPct(0);
    setIsBuffering(false);
    setStallError(false);
    setShowRecommendations(false);
    setResuming(false);
    setSubtitleText("");
  }, [hash]);

  /* ---- fullscreen sync ---- */
  useEffect(() => {
    const onChange = () => setIsFullscreen(!!document.fullscreenElement);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  /* ---- transient seek feedback ---- */
  useEffect(() => {
    if (!seekFlash) return;
    const id = window.setTimeout(() => setSeekFlash(null), 650);
    return () => window.clearTimeout(id);
  }, [seekFlash]);

  /* ---- tuner auto-close when its preconditions fall ---- */
  useEffect(() => {
    if (!isAdmin || aiEnabled || !hasSubtitle || !subsEnabled) {
      setTunerOpen(false);
    }
  }, [isAdmin, aiEnabled, hasSubtitle, subsEnabled, setTunerOpen]);

  /* ---- recompute the subtitle line when tracks/offset toggle ---- */
  useEffect(() => {
    const video = videoRef.current;
    const time = video ? video.currentTime : 0;
    const activeCues =
      aiEnabled && aiCues.length > 0 ? aiCues : subsEnabled ? subCues : [];
    setSubtitleText(
      activeCues.length ? findCue(activeCues, time + subOffset) : "",
    );
  }, [aiEnabled, aiCues, subsEnabled, subCues, subOffset]);

  /* ---- core actions ---- */
  const togglePlay = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.paused) {
      if (showRecRef.current) {
        /* Legacy: fade the pause overlays out for 700ms before resuming. */
        setResuming(true);
        window.setTimeout(() => {
          videoRef.current?.play().catch(() => {});
        }, RESUME_FADE_MS);
      } else {
        void video.play().catch(() => {});
      }
    } else {
      video.pause();
    }
  }, []);

  const seekTo = useCallback(
    (time: number) => {
      const video = videoRef.current;
      if (!video) return;
      const target = clamp(time, 0, video.duration || duration || time);
      video.currentTime = target;
      setCurrentTime(target);
    },
    [duration],
  );

  const seekBy = useCallback((delta: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.currentTime = clamp(
      video.currentTime + delta,
      0,
      video.duration || Number.MAX_SAFE_INTEGER,
    );
    setSeekFlash({ dir: delta < 0 ? "back" : "fwd", id: Date.now() });
  }, []);

  useEffect(() => {
    const rewind = (event: Event) => {
      const seconds = Number((event as CustomEvent).detail);
      if (seconds > 0 && seconds <= 120) seekBy(-seconds);
    };
    window.addEventListener("astra:rewind", rewind);
    return () => window.removeEventListener("astra:rewind", rewind);
  }, [seekBy]);

  const changeVolume = useCallback((value: number) => {
    const video = videoRef.current;
    if (!video) return;
    const next = clamp(value, 0, 1);
    video.volume = next;
    if (audioRef.current) audioRef.current.volume = next;
  }, []);

  const toggleMute = useCallback(() => {
    const video = videoRef.current;
    if (!video) return;
    if (video.volume === 0) {
      changeVolume(
        previousVolumeRef.current > 0 ? previousVolumeRef.current : 1,
      );
    } else {
      previousVolumeRef.current = video.volume;
      changeVolume(0);
    }
  }, [changeVolume]);

  const applyRate = useCallback((rate: number) => {
    const video = videoRef.current;
    if (!video) return;
    video.playbackRate = rate;
  }, []);

  const stepRate = useCallback(
    (direction: 1 | -1) => {
      const current = videoRef.current?.playbackRate ?? 1;
      let index = PLAYBACK_SPEEDS.findIndex(
        (speed) => Math.abs(speed - current) < 0.001,
      );
      if (index === -1) index = PLAYBACK_SPEEDS.indexOf(1);
      const next =
        PLAYBACK_SPEEDS[
          clamp(index + direction, 0, PLAYBACK_SPEEDS.length - 1)
        ];
      applyRate(next);
    },
    [applyRate],
  );

  const toggleFullscreen = useCallback(() => {
    if (!document.fullscreenElement) {
      containerRef.current?.requestFullscreen().catch(() => {});
    } else {
      void document.exitFullscreen();
    }
  }, []);

  const toggleFit = useCallback(() => {
    const current = usePlayerSettings.getState().objectFit;
    setObjectFit(current === "contain" ? "cover" : "contain");
  }, [setObjectFit]);

  const handleToggleTuner = useCallback(() => {
    if (!subsEnabled) enableSubtitles();
    setTunerOpen((prev) => !prev);
  }, [subsEnabled, enableSubtitles, setTunerOpen]);

  /* ---- keyboard shortcuts ---- */
  usePlayerShortcuts({
    exitOpen: showExit,
    onExitConfirm: () => navigate("/"),
    onExitCancel: () => setShowExit(false),
    handlers: {
      Space: () => togglePlay(),
      ArrowLeft: () => seekBy(-10),
      ArrowRight: () => seekBy(10),
      ArrowUp: () => stepRate(1),
      ArrowDown: () => stepRate(-1),
      KeyF: () => toggleFullscreen(),
      KeyX: () => toggleFit(),
      KeyP: () => sendToPiP(),
      KeyM: () => toggleMute(),
      Escape: () => setShowExit(true),
    },
  });

  /* ---- video element handlers ---- */
  const bootRef = useRef<string | null>(null);

  const handleLoadedMetadata = () => {
    const video = videoRef.current;
    if (!video || !content) return;
    setDuration(video.duration);

    if (bootRef.current === content.data.hash) return;
    bootRef.current = content.data.hash;

    const progress = content.data.progress;
    const pip = pipStateRef.current;
    const fromPiP = pip && pip.hash === content.data.hash ? pip : null;

    video.volume = clamp(fromPiP?.volume ?? volume, 0, 1);
    video.playbackRate = fromPiP?.playbackRate ?? playbackRate;

    if (fromPiP) {
      /* Resume-from-PiP beats server progress: freshest position wins. */
      video.currentTime = fromPiP.currentTime;
      setCurrentTime(fromPiP.currentTime);
      deactivatePiP();
    } else if (at !== null && Number.isFinite(Number(at)) && Number(at) >= 0) {
      video.currentTime = Math.min(Number(at), video.duration || Number(at));
      setCurrentTime(video.currentTime);
    } else if (
      progress?.time &&
      video.duration > 0 &&
      progress.time / video.duration <= 0.95
    ) {
      /* Legacy: above 95% watched, restart from the beginning. */
      video.currentTime = progress.time;
      setCurrentTime(progress.time);
    }

    video.play().catch(() => {
      /* autoplay may be blocked; the big play button takes over */
      setIsBuffering(false);
    });
  };

  const handleTimeUpdate = () => {
    const video = videoRef.current;
    if (!video) return;
    const time = video.currentTime;
    setCurrentTime(time);
    audio.sync(false);

    const activeCues =
      aiEnabled && aiCues.length > 0 ? aiCues : subsEnabled ? subCues : [];
    setSubtitleText(
      activeCues.length ? findCue(activeCues, time + subOffset) : "",
    );

    if (!scheduled) nextUp.handleTime(time, video.duration || duration);
  };

  const handleProgress = () => {
    const video = videoRef.current;
    if (!video || video.buffered.length === 0 || !video.duration) return;
    const end = video.buffered.end(video.buffered.length - 1);
    setBufferedPct((end / video.duration) * 100);
  };

  const handlePlay = () => {
    setIsPlaying(true);
    setStallError(false);
    setShowRecommendations(false);
    setResuming(false);
    audio.onVideoPlay();
  };

  const handlePause = () => {
    const video = videoRef.current;
    setIsPlaying(false);
    clearBuffering();
    audio.onVideoPause();
    if (!video?.ended) {
      setShowRecommendations(true);
    }
  };

  const handleEnded = () => {
    setIsPlaying(false);
    audio.onVideoEnded();
    if (scheduled) {
      const [next, ...queue] = state.queue;
      if (next)
        navigate("/player/" + next.hash + "?at=" + next.at, {
          replace: true,
          state: { continuing: true, kind: next.kind, surface, queue },
        });
      else
        navigate(surface === "channel" ? "/cinema?view=channel" : "/cinema", {
          replace: true,
        });
    } else nextUp.handleEnded();
  };

  const handleVolumeChangeEvent = () => {
    const video = videoRef.current;
    if (video) setVolume(video.volume);
  };

  const handleRateChangeEvent = () => {
    const video = videoRef.current;
    if (!video) return;
    audio.onVideoRateChange();
    setPlaybackRate(video.playbackRate);
  };

  /* ---- tap / double-tap stage (mobile ±10s halves) ---- */
  const lastTapRef = useRef<{ time: number; x: number } | null>(null);
  const tapTimerRef = useRef<number | undefined>(undefined);

  const handleStageTap = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (event.pointerType === "mouse") {
      togglePlay();
      return;
    }
    const now = Date.now();
    const x = event.clientX;
    const last = lastTapRef.current;
    if (last && now - last.time < DOUBLE_TAP_MS && Math.abs(x - last.x) < 80) {
      if (tapTimerRef.current) window.clearTimeout(tapTimerRef.current);
      lastTapRef.current = null;
      const width = containerRef.current?.clientWidth ?? window.innerWidth;
      seekBy(x < width / 2 ? -10 : 10);
      return;
    }
    lastTapRef.current = { time: now, x };
    if (tapTimerRef.current) window.clearTimeout(tapTimerRef.current);
    tapTimerRef.current = window.setTimeout(() => controls.toggle(), 330);
  };

  /* ---- not found ---- */
  if (failed) {
    return (
      <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-black px-4 text-center">
        <p className="font-display text-xl font-semibold">
          {t("player.notFound")}
        </p>
        <Link
          to="/"
          className="bg-aurora rounded-pill px-6 py-2.5 text-sm font-semibold text-white"
        >
          {t("player.backHome")}
        </Link>
      </div>
    );
  }

  const backdropUrl = content
    ? content.type === "episode"
      ? content.data.media_info?.backdrop || content.data.cover
      : content.data.backdrop || content.data.cover
    : null;

  const nextEpisode = episode?.next_episode ?? null;
  const nextMovie = movie?.next_movie ?? null;

  return (
    <div
      ref={containerRef}
      className={`projector relative h-dvh w-full overflow-hidden bg-black select-none ${
        controls.visible ? "" : "cursor-none"
      }`}
      onMouseMove={() => controls.poke()}
      onMouseLeave={() => controls.hide()}
    >
      {/* ---- loading ---- */}
      {!content && (
        <div className="absolute inset-0 z-40 flex flex-col items-center justify-center gap-5 bg-black">
          <div
            className="h-14 w-14 animate-spin rounded-full"
            style={{
              background:
                "conic-gradient(from 0deg, transparent 0deg 120deg, var(--color-primary) 250deg, var(--color-aurora-2) 360deg)",
              WebkitMask:
                "radial-gradient(farthest-side, transparent calc(100% - 5px), #000 calc(100% - 4px))",
              mask: "radial-gradient(farthest-side, transparent calc(100% - 5px), #000 calc(100% - 4px))",
            }}
            role="status"
            aria-label={t("player.loading")}
          />
          <p className="text-sm text-text-muted">{t("player.loading")}</p>
        </div>
      )}

      {content && (
        <>
          <video
            ref={videoRef}
            className="absolute inset-0 h-full w-full"
            style={{ objectFit }}
            poster={backdropUrl ?? undefined}
            crossOrigin="anonymous"
            preload="metadata"
            playsInline
            onLoadedMetadata={handleLoadedMetadata}
            onTimeUpdate={handleTimeUpdate}
            onProgress={handleProgress}
            onPlay={handlePlay}
            onPause={handlePause}
            onEnded={handleEnded}
            onSeeked={() => {
              audio.onVideoSeeked();
              setIsBuffering(false);
            }}
            onWaiting={() => {
              markBuffering();
              audio.onVideoWaiting();
            }}
            onStalled={markBuffering}
            onCanPlay={clearBuffering}
            onPlaying={() => {
              clearBuffering();
              audio.onVideoPlaying();
            }}
            onRateChange={handleRateChangeEvent}
            onVolumeChange={handleVolumeChangeEvent}
          />
          <audio ref={audioRef} preload="metadata" crossOrigin="anonymous" />

          {/* Tap stage: click = play/pause, mobile double-tap = ±10s */}
          <div
            className="absolute inset-0 z-[4]"
            onPointerUp={handleStageTap}
            aria-hidden="true"
          />

          {/* Dimmed blurred backdrop while paused */}
          <AnimatePresence>
            {!isPlaying && (
              <motion.div
                key="pause-backdrop"
                className="pointer-events-none absolute inset-0 z-[6]"
                initial={{ opacity: 0 }}
                animate={{ opacity: resuming ? 0 : 1 }}
                exit={{ opacity: 0 }}
                transition={{
                  duration: resuming ? RESUME_FADE_MS / 1000 : 0.5,
                }}
              >
                {backdropUrl && (
                  <div
                    className="absolute inset-0 scale-105 bg-cover bg-center opacity-30 blur-[7px]"
                    style={{ backgroundImage: `url(${backdropUrl})` }}
                  />
                )}
                <div className="absolute inset-0 bg-[radial-gradient(80%_80%_at_50%_35%,transparent_0%,rgba(5,6,10,0.55)_70%,rgba(5,6,10,0.85)_100%)]" />
                <div className="absolute inset-0 bg-black/45" />
              </motion.div>
            )}
          </AnimatePresence>

          {/* X-Ray + pause navigation */}
          <AnimatePresence>
            {showRecommendations && !isPlaying && (
              <motion.div
                key="paused-ui"
                className="pointer-events-none absolute inset-0 z-10"
                initial={{ opacity: 0 }}
                animate={{ opacity: resuming ? 0 : 1 }}
                exit={{ opacity: 0 }}
                transition={{
                  duration: resuming ? RESUME_FADE_MS / 1000 : 0.3,
                }}
              >
                <XRayPanel content={content} />
                <PauseOverlay content={content} onResume={togglePlay} />
              </motion.div>
            )}
          </AnimatePresence>

          {/* Custom subtitle overlay */}
          <SubtitleOverlay
            text={subtitleText}
            controlsVisible={controls.visible}
          />

          {/* Seek feedback (arrows / double-tap) */}
          <AnimatePresence>
            {seekFlash && (
              <div
                key={seekFlash.id}
                className={`pointer-events-none absolute top-1/2 z-20 -translate-y-1/2 ${
                  seekFlash.dir === "back" ? "left-[12%]" : "right-[12%]"
                }`}
              >
                <motion.div
                  initial={
                    reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.6 }
                  }
                  animate={{ opacity: 1, scale: 1 }}
                  exit={
                    reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 1.15 }
                  }
                  transition={{ duration: 0.25 }}
                  className="glass flex h-20 w-20 flex-col items-center justify-center rounded-full"
                >
                  {seekFlash.dir === "back" ? (
                    <RotateCcw size={22} aria-hidden="true" />
                  ) : (
                    <RotateCw size={22} aria-hidden="true" />
                  )}
                  <span className="mt-0.5 text-[11px] font-bold">10s</span>
                </motion.div>
              </div>
            )}
          </AnimatePresence>

          {/* Buffering ring */}
          {isBuffering && (
            <div className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center">
              <div
                className="h-16 w-16 animate-spin rounded-full"
                style={{
                  background:
                    "conic-gradient(from 0deg, transparent 0deg 120deg, var(--color-primary) 250deg, var(--color-aurora-2) 360deg)",
                  WebkitMask:
                    "radial-gradient(farthest-side, transparent calc(100% - 5px), #000 calc(100% - 4px))",
                  mask: "radial-gradient(farthest-side, transparent calc(100% - 5px), #000 calc(100% - 4px))",
                }}
                role="status"
                aria-label={t("player.buffering")}
              />
            </div>
          )}

          {playbackError && (
            <div className="absolute inset-0 z-30 flex items-center justify-center bg-black/70 px-6 text-center backdrop-blur-sm">
              <div className="glass max-w-md rounded-3xl px-7 py-6 shadow-2xl ring-1 ring-white/10">
                <p className="font-display text-xl font-semibold text-white">
                  {t("player.playbackError.title")}
                </p>
                <p className="mt-2 text-sm leading-relaxed text-white/65">
                  {t(`player.playbackError.${playbackError}`)}
                </p>
                {playbackError === "legacy" ? (
                  <Link className="jf-play mt-5" to={`/explore?hash=${hash}`}>
                    {copy("Explorar conexões", "Explore connections")}
                  </Link>
                ) : (
                  <button
                    type="button"
                    onClick={retryMedia}
                    className="bg-aurora mx-auto mt-5 flex items-center gap-2 rounded-full px-5 py-2.5 text-sm font-semibold text-white shadow-lg transition-transform hover:scale-105"
                  >
                    <RefreshCw size={17} aria-hidden="true" />
                    {t("player.playbackError.retry")}
                  </button>
                )}
              </div>
            </div>
          )}

          {/* Big aurora play button while paused */}
          <AnimatePresence>
            {!isPlaying && !showExit && !isBuffering && !playbackError && (
              <div
                key="big-play"
                className="pointer-events-none absolute inset-0 z-20 flex items-center justify-center"
              >
                <motion.button
                  type="button"
                  onClick={togglePlay}
                  aria-label={t("player.play")}
                  className="pointer-events-auto"
                  initial={
                    reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.7 }
                  }
                  animate={{ opacity: resuming ? 0 : 1, scale: 1 }}
                  exit={
                    reduceMotion ? { opacity: 0 } : { opacity: 0, scale: 0.7 }
                  }
                  transition={{ type: "spring", stiffness: 260, damping: 22 }}
                >
                  <span className="bg-aurora flex h-20 w-20 items-center justify-center rounded-full shadow-[0_0_70px_rgb(var(--primary-rgb)/0.6)] ring-1 ring-white/25 transition-transform duration-200 hover:scale-105 md:h-24 md:w-24">
                    <Play
                      size={40}
                      fill="currentColor"
                      className="ml-1.5 text-white"
                      aria-hidden="true"
                    />
                  </span>
                </motion.button>
              </div>
            )}
          </AnimatePresence>

          {/* Top chrome */}
          <TitleBar visible={controls.visible} content={content} />

          {aiEnabled && (subtitlePlan || aiStatus.status === "failed") && (
            <section
              role="dialog"
              aria-label={copy("Legendas", "Subtitles")}
              className="caption-plan glass absolute inset-x-4 bottom-28 z-50 mx-auto max-w-lg rounded-card p-6"
              onClick={(e) => e.stopPropagation()}
            >
              <h2 className="mb-2 font-display text-xl">
                {copy("Legendas", "Subtitles")} · {aiLanguage.toUpperCase()}
              </h2>
              <p className="mb-5 text-sm">
                {subtitlePlan === "reuse"
                  ? copy(
                      "Há uma legenda disponível neste idioma. Posso usar essa faixa sem transcrever o áudio.",
                      "An existing track can be reused without transcription.",
                    )
                  : subtitlePlan === "paid"
                    ? copy(
                        `Transcrever até ${Math.ceil((content.data.duration || duration || 0) / 60)} min de áudio no idioma selecionado. O provedor externo pode cobrar pelo processamento. A faixa será no idioma falado.`,
                        "Transcribe speech in the selected language. External provider charges may apply. Captions stay in the spoken language.",
                      )
                    : subtitlePlan === "unavailable"
                      ? copy(
                          "Não há faixa neste idioma e a geração está indisponível ou excede o limite deste ambiente.",
                          "No track in this language. Generation is unavailable or exceeds the configured limit.",
                        )
                      : copy(
                          "Não foi possível carregar as legendas.",
                          "Unable to load subtitles.",
                        )}
              </p>
              <div className="flex items-center gap-4">
                {subtitlePlan && subtitlePlan !== "unavailable" && (
                  <button className="jf-play" onClick={confirmSubtitles}>
                    {subtitlePlan === "paid"
                      ? copy("Transcrever", "Transcribe")
                      : copy("Usar legenda", "Use captions")}
                  </button>
                )}
                <button onClick={toggleAi}>{t("common.close")}</button>
              </div>
            </section>
          )}

          {/* Bottom chrome */}
          <ControlsBar
            visible={controls.visible}
            isPlaying={isPlaying}
            currentTime={currentTime}
            duration={duration}
            bufferedPct={bufferedPct}
            previewSrc={content.data.media}
            volume={volume}
            playbackRate={playbackRate}
            objectFit={objectFit}
            isFullscreen={isFullscreen}
            hasSubtitle={hasSubtitle}
            subtitlesEnabled={subsEnabled}
            showTuner={isAdmin && hasSubtitle && !aiEnabled}
            tunerOpen={tunerOpen}
            showAi={isAdmin}
            aiEnabled={aiEnabled}
            aiStatus={aiStatus}
            audioTracks={content.data.audio_tracks ?? []}
            selectedAudioTrackId={audio.selectedTrackId}
            qualityLevels={levels}
            selectedQuality={selectedLevel}
            canPiP={content.type === "movie"}
            onTogglePlay={togglePlay}
            onSeek={seekTo}
            onSeekBy={seekBy}
            onVolumeChange={changeVolume}
            onToggleMute={toggleMute}
            onRateChange={applyRate}
            onToggleSubtitles={toggleSubtitles}
            onToggleTuner={handleToggleTuner}
            onToggleAi={toggleAi}
            aiLanguage={aiLanguage}
            onAiLanguage={enableWithLanguage}
            onSelectAudioTrack={audio.selectTrack}
            onSelectQuality={setLevel}
            onToggleFit={toggleFit}
            onPiP={sendToPiP}
            onToggleFullscreen={toggleFullscreen}
            onMenuPin={controls.pin}
          />

          {/* Admin subtitle sync tuner */}
          <AnimatePresence>
            {isAdmin &&
              hasSubtitle &&
              subsEnabled &&
              !aiEnabled &&
              tunerOpen && (
                <OffsetTuner
                  key="offset-tuner"
                  offset={subOffset}
                  onAdjust={adjustOffset}
                  onReset={resetOffset}
                  onClose={() => setTunerOpen(false)}
                />
              )}
          </AnimatePresence>

          {/* Next episode prompt (last 20s, autoplay countdown in last 10s) */}
          <AnimatePresence>
            {nextUp.showEpisodePrompt && nextEpisode && (
              <NextUpCard
                key="next-episode"
                label={t("player.nextUp.nextEpisode")}
                title={[
                  episodeCode(
                    nextEpisode.season_number ?? nextEpisode.season,
                    nextEpisode.number,
                  ),
                  nextEpisode.title || nextEpisode.name,
                ]
                  .filter(Boolean)
                  .join(" — ")}
                cover={nextEpisode.cover}
                countdown={nextUp.autoPlayCountdown}
                onCancel={nextUp.cancelEpisodePrompt}
                onPlayNow={() => navigate(`/player/${nextEpisode.hash}`)}
              />
            )}
          </AnimatePresence>

          {/* Next movie follows the media clock */}
          <AnimatePresence>
            {nextUp.showMovieTimer && nextMovie && (
              <NextUpCard
                key="next-movie"
                label={t("player.nextUp.next")}
                title={nextMovie.title || nextMovie.name || ""}
                sub={yearOf(nextMovie.date)}
                cover={nextMovie.cover}
                countdown={nextUp.movieCountdown}
                onCancel={nextUp.cancelMovieTimer}
                onPlayNow={() => navigate(`/player/${nextMovie.hash}`)}
              />
            )}
          </AnimatePresence>
        </>
      )}

      {/* Exit confirmation (Esc) */}
      <ExitModal
        open={showExit}
        onConfirm={() => navigate("/")}
        onCancel={() => setShowExit(false)}
      />
    </div>
  );
}
