import {
  AudioLines,
  Captions,
  Expand,
  Maximize,
  Minimize,
  Pause,
  PictureInPicture2,
  Play,
  RotateCcw,
  RotateCw,
  Settings2,
  Shrink,
  Sparkles,
  Timer,
} from "lucide-react";
import { motion } from "motion/react";
import { useTranslation } from "react-i18next";

import type { AiSubtitleStatus } from "../../hooks/useAiSubtitles";
import type { QualityLevel } from "../../hooks/useHls";
import type { PlayerObjectFit } from "../../lib/store";
import type { AudioTrackInfo } from "../../lib/types";
import { CtrlButton } from "./CtrlButton";
import { formatTime, PLAYBACK_SPEEDS } from "./format";
import { PlayerMenu } from "./PlayerMenu";
import { ProgressBar } from "./ProgressBar";
import { VolumeControl } from "./VolumeControl";

interface ControlsBarProps {
  visible: boolean;
  isPlaying: boolean;
  currentTime: number;
  duration: number;
  bufferedPct: number;
  /** Progressive source for live hover thumbnails (null for HLS). */
  previewSrc?: string | null;
  volume: number;
  playbackRate: number;
  objectFit: PlayerObjectFit;
  isFullscreen: boolean;
  hasSubtitle: boolean;
  subtitlesEnabled: boolean;
  showTuner: boolean;
  tunerOpen: boolean;
  showAi: boolean;
  aiEnabled: boolean;
  aiStatus: { status: AiSubtitleStatus; progress: number };
  audioTracks: AudioTrackInfo[];
  selectedAudioTrackId: number | null;
  qualityLevels: QualityLevel[];
  selectedQuality: number;
  canPiP: boolean;
  onTogglePlay: () => void;
  onSeek: (time: number) => void;
  onSeekBy: (delta: number) => void;
  onVolumeChange: (volume: number) => void;
  onToggleMute: () => void;
  onRateChange: (rate: number) => void;
  onToggleSubtitles: () => void;
  onToggleTuner: () => void;
  onToggleAi: () => void;
  aiLanguage: string;
  onAiLanguage: (language:string) => void;
  onSelectAudioTrack: (id: number | null) => void;
  onSelectQuality: (level: number) => void;
  onToggleFit: () => void;
  onPiP: () => void;
  onToggleFullscreen: () => void;
  onMenuPin: (open: boolean) => void;
}

/** Bottom chrome: aurora timeline + full control row over a cinematic scrim. */
export function ControlsBar(props: ControlsBarProps) {
  const { t } = useTranslation();
  const {
    visible,
    isPlaying,
    currentTime,
    duration,
    bufferedPct,
    volume,
    playbackRate,
    objectFit,
    isFullscreen,
    hasSubtitle,
    subtitlesEnabled,
    showTuner,
    tunerOpen,
    showAi,
    aiEnabled,
    aiStatus,
    audioTracks,
    selectedAudioTrackId,
    qualityLevels,
    selectedQuality,
    canPiP,
  } = props;

  const aiLabel =
    aiStatus.status === "completed"
      ? aiEnabled
        ? t("player.ai.active")
        : t("player.ai.available")
      : aiStatus.status === "processing"
        ? t("player.ai.processing", {
            progress: Math.round(aiStatus.progress),
          })
        : aiStatus.status === "failed"
          ? t("player.ai.failed")
          : t("player.ai.start");

  const sortedLevels = [...qualityLevels].sort(
    (a, b) => (b.height || 0) - (a.height || 0),
  );

  return (
    <motion.div
      className="screen-console absolute inset-x-0 bottom-0 z-30"
      initial={false}
      animate={{ opacity: visible ? 1 : 0, y: visible ? 0 : 24 }}
      transition={{ duration: 0.25, ease: [0.22, 1, 0.36, 1] }}
      style={{ pointerEvents: visible ? "auto" : "none" }}
      aria-hidden={!visible}
    >
      <div className="bg-gradient-to-t from-black/95 via-black/55 to-transparent px-3 pt-20 pb-2 md:px-6 md:pb-4">
        <ProgressBar
          currentTime={currentTime}
          duration={duration}
          bufferedPct={bufferedPct}
          onSeek={props.onSeek}
          previewSrc={props.previewSrc}
          onPin={props.onMenuPin}
        />

        <div className="screen-buttons mt-0.5 flex items-center gap-0.5 md:gap-1">
          {/* Play / pause */}
          <CtrlButton
            label={isPlaying ? t("player.pause") : t("player.play")}
            onClick={props.onTogglePlay}
            className="hover:scale-110"
          >
            {isPlaying ? (
              <Pause size={22} fill="currentColor" aria-hidden="true" />
            ) : (
              <Play size={22} fill="currentColor" aria-hidden="true" />
            )}
          </CtrlButton>

          {/* ±10s — hidden on phones, where double-tap seeking covers it. */}
          <CtrlButton
            label={t("player.skipBack")}
            onClick={() => props.onSeekBy(-10)}
            className="max-sm:hidden"
          >
            <RotateCcw size={19} aria-hidden="true" />
            <span className="absolute inset-0 flex items-center justify-center pt-0.5 text-[6.5px] font-bold">
              10
            </span>
          </CtrlButton>
          <CtrlButton
            label={t("player.skipForward")}
            onClick={() => props.onSeekBy(10)}
            className="max-sm:hidden"
          >
            <RotateCw size={19} aria-hidden="true" />
            <span className="absolute inset-0 flex items-center justify-center pt-0.5 text-[6.5px] font-bold">
              10
            </span>
          </CtrlButton>

          <VolumeControl
            volume={volume}
            onChange={props.onVolumeChange}
            onToggleMute={props.onToggleMute}
          />

          {/* Time */}
          <div className="timecode mx-1.5 flex items-baseline gap-1 text-[13px] font-medium tabular-nums md:mx-2.5">
            <span className="text-white">{formatTime(currentTime)}</span>
            <span className="text-white/35">/</span>
            <span className="text-white/60">{formatTime(duration)}</span>
          </div>

          <div className="min-w-2 flex-1" />

          {/* Playback speed */}
          <PlayerMenu
            label={t("player.speed")}
            heading={t("player.speed")}
            icon={
              <span className="min-w-6 text-[13px] font-bold tabular-nums">
                {playbackRate}x
              </span>
            }
            buttonActive={playbackRate !== 1}
            items={PLAYBACK_SPEEDS.map((speed) => ({
              key: String(speed),
              label: speed === 1 ? t("player.speedNormal") : `${speed}x`,
              active: Math.abs(playbackRate - speed) < 0.001,
            }))}
            onSelect={(key) => props.onRateChange(parseFloat(key))}
            onOpenChange={props.onMenuPin}
          />

          {/* Subtitles */}
          {hasSubtitle && (
            <CtrlButton
              label={
                subtitlesEnabled
                  ? t("player.subtitlesOff")
                  : t("player.subtitlesOn")
              }
              active={subtitlesEnabled}
              onClick={props.onToggleSubtitles}
            >
              <Captions size={21} aria-hidden="true" />
            </CtrlButton>
          )}

          {/* Subtitle sync tuner (admin) */}
          {showTuner && (
            <CtrlButton
              label={t("player.sync.open")}
              active={tunerOpen}
              onClick={props.onToggleTuner}
            >
              <Timer size={20} aria-hidden="true" />
            </CtrlButton>
          )}

          {/* AI subtitles (admin) */}
          {showAi && (
            <PlayerMenu
              label={aiLabel}
              heading={aiLabel}
              icon={<><Sparkles size={20} aria-hidden="true" />{aiStatus.status === "processing" &&
                <span className="absolute -top-0.5 -right-1 rounded-pill bg-aurora px-1 text-[8px] font-bold text-white">{Math.round(aiStatus.progress)}%</span>}</>}
              buttonActive={aiEnabled}
              items={[
                ...(aiEnabled ? [{key:"off", label:t("common.cancel")}] : []),
                ...[["pt","Português"],["en","English"],["es","Español"],["ja","日本語"],["fr","Français"],["ko","한국어"]].map(([key,label])=>({key,label,active:aiEnabled && props.aiLanguage===key})),
              ]}
              onSelect={(key) => key === "off" ? props.onToggleAi() : props.onAiLanguage(key)}
              onOpenChange={props.onMenuPin}
            />
          )}

          {/* External audio tracks */}
          {audioTracks.length > 0 && (
            <PlayerMenu
              label={t("player.audio")}
              heading={t("player.audio")}
              icon={<AudioLines size={20} aria-hidden="true" />}
              buttonActive={selectedAudioTrackId !== null}
              items={[
                {
                  key: "original",
                  label: t("player.audioOriginal"),
                  active: selectedAudioTrackId === null,
                },
                ...audioTracks.map((track) => ({
                  key: String(track.id),
                  label: `${track.label} (${track.language.toUpperCase()})`,
                  active: selectedAudioTrackId === track.id,
                })),
              ]}
              onSelect={(key) =>
                props.onSelectAudioTrack(key === "original" ? null : Number(key))
              }
              onOpenChange={props.onMenuPin}
            />
          )}

          {/* HLS quality ladder */}
          {qualityLevels.length > 0 && (
            <PlayerMenu
              label={t("player.quality")}
              heading={t("player.quality")}
              icon={<Settings2 size={20} aria-hidden="true" />}
              buttonActive={selectedQuality !== -1}
              items={[
                {
                  key: "-1",
                  label: t("player.qualityAuto"),
                  active: selectedQuality === -1,
                },
                ...sortedLevels.map((level) => ({
                  key: String(level.index),
                  label: level.height
                    ? `${level.height}p`
                    : `${Math.round((level.bitrate || 0) / 1000)} kbps`,
                  active: selectedQuality === level.index,
                })),
              ]}
              onSelect={(key) => props.onSelectQuality(Number(key))}
              onOpenChange={props.onMenuPin}
            />
          )}

          {/* Object-fit */}
          <CtrlButton
            label={
              objectFit === "contain"
                ? t("player.fitFill")
                : t("player.fitContain")
            }
            active={objectFit === "cover"}
            onClick={props.onToggleFit}
          >
            {objectFit === "contain" ? (
              <Expand size={20} aria-hidden="true" />
            ) : (
              <Shrink size={20} aria-hidden="true" />
            )}
          </CtrlButton>

          {/* In-app PiP (movies only) */}
          {canPiP && (
            <CtrlButton label={t("player.pip.send")} onClick={props.onPiP}>
              <PictureInPicture2 size={20} aria-hidden="true" />
            </CtrlButton>
          )}

          {/* Fullscreen */}
          <CtrlButton
            label={
              isFullscreen
                ? t("player.fullscreenExit")
                : t("player.fullscreenEnter")
            }
            active={isFullscreen}
            onClick={props.onToggleFullscreen}
          >
            {isFullscreen ? (
              <Minimize size={20} aria-hidden="true" />
            ) : (
              <Maximize size={20} aria-hidden="true" />
            )}
          </CtrlButton>
        </div>
      </div>
    </motion.div>
  );
}
