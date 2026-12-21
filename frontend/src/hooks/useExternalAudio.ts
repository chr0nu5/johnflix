import { RefObject, useCallback, useEffect, useState } from "react";

import type { AudioTrackInfo } from "../lib/types";

/** Re-sync threshold between the video clock and the external track. */
const MAX_DRIFT_SECONDS = 0.35;

/**
 * External multi-audio: a hidden <audio> element kept in lockstep with the
 * <video>. While a track is selected the video is muted and every playback
 * event (play/pause/ended/seeked/waiting/playing/ratechange) is mirrored.
 */
export function useExternalAudio({
  videoRef,
  audioRef,
  tracks,
  volume,
  playbackRate,
  contentKey,
}: {
  videoRef: RefObject<HTMLVideoElement | null>;
  audioRef: RefObject<HTMLAudioElement | null>;
  tracks: AudioTrackInfo[];
  volume: number;
  playbackRate: number;
  contentKey: string | undefined;
}) {
  const [selectedTrackId, setSelectedTrackId] = useState<number | null>(null);

  useEffect(() => {
    setSelectedTrackId(null);
  }, [contentKey]);

  const selectedTrack =
    tracks.find((track) => track.id === selectedTrackId) || null;

  const sync = useCallback(
    (force = false) => {
      const video = videoRef.current;
      const audio = audioRef.current;
      if (!video || !audio || !selectedTrack) return;

      const targetTime = Math.max(
        0,
        video.currentTime + (selectedTrack.time_offset || 0),
      );
      const drift = Math.abs((audio.currentTime || 0) - targetTime);

      if (force || drift > MAX_DRIFT_SECONDS) {
        try {
          audio.currentTime = targetTime;
        } catch {
          /* some browsers reject currentTime before metadata is ready */
        }
      }
    },
    [audioRef, videoRef, selectedTrack],
  );

  /* Source + base properties follow the selected track. */
  useEffect(() => {
    const video = videoRef.current;
    const audio = audioRef.current;
    if (!video || !audio) return;

    if (!selectedTrack?.url) {
      audio.pause();
      audio.removeAttribute("src");
      audio.load();
      video.muted = false;
      return;
    }

    if (audio.src !== selectedTrack.url) {
      audio.src = selectedTrack.url;
      audio.load();
    }

    video.muted = true;
    audio.volume = volume;
    audio.playbackRate = video.playbackRate || playbackRate;
    sync(true);

    if (!video.paused) {
      void audio.play().catch((error) => {
        console.warn("External audio playback blocked:", error);
      });
    }
  }, [audioRef, videoRef, selectedTrack, volume, playbackRate, sync]);

  /* Cleanup on unmount: silence the track and unmute the video. */
  useEffect(() => {
    return () => {
      const audio = audioRef.current;
      if (audio) {
        audio.pause();
        audio.removeAttribute("src");
      }
      const video = videoRef.current;
      if (video) {
        video.muted = false;
      }
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const play = useCallback(() => {
    const video = videoRef.current;
    const audio = audioRef.current;
    if (!video || !audio || !selectedTrack) return;
    sync(true);
    audio.volume = video.volume;
    audio.playbackRate = video.playbackRate || playbackRate;
    void audio.play().catch((error) => {
      console.warn("External audio playback blocked:", error);
    });
  }, [audioRef, videoRef, playbackRate, selectedTrack, sync]);

  const pause = useCallback(() => {
    audioRef.current?.pause();
  }, [audioRef]);

  const onVideoSeeked = useCallback(() => {
    const video = videoRef.current;
    sync(true);
    if (video && !video.paused) play();
  }, [videoRef, play, sync]);

  const onVideoRateChange = useCallback(() => {
    const video = videoRef.current;
    const audio = audioRef.current;
    if (video && audio) audio.playbackRate = video.playbackRate;
  }, [audioRef, videoRef]);

  return {
    selectedTrack,
    selectedTrackId,
    selectTrack: setSelectedTrackId,
    sync,
    onVideoPlay: play,
    onVideoPause: pause,
    onVideoEnded: pause,
    onVideoSeeked,
    onVideoWaiting: pause,
    onVideoPlaying: play,
    onVideoRateChange,
  };
}
