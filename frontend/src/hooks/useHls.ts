import type Hls from "hls.js";
import { RefObject, useCallback, useEffect, useRef, useState } from "react";

export interface QualityLevel {
  index: number;
  height?: number;
  bitrate?: number;
}

export type PlaybackSourceError =
  | "legacy"
  | "network"
  | "media"
  | "unsupported";

const MAX_FATAL_NETWORK_RECOVERIES = 3;
const MAX_FATAL_MEDIA_RECOVERIES = 3;

/**
 * Attach progressive or HLS media to the video element.
 *
 * MSE-capable browsers always use hls.js. Some Chromium/Electron builds
 * advertise partial native HLS support but fail on fMP4 audio or byte-range
 * playlists, so native HLS is only used when MSE is unavailable.
 */
export function useHls(
  videoRef: RefObject<HTMLVideoElement | null>,
  src: string | undefined,
) {
  const hlsRef = useRef<Hls | null>(null);
  const [levels, setLevels] = useState<QualityLevel[]>([]);
  /** -1 = automatic ABR (hls.js convention). */
  const [selectedLevel, setSelectedLevel] = useState(-1);
  const [isHls, setIsHls] = useState(false);
  const [error, setError] = useState<PlaybackSourceError | null>(null);
  const [retryVersion, setRetryVersion] = useState(0);

  useEffect(() => {
    const video = videoRef.current;
    if (!video || !src) return;

    let disposed = false;
    let networkRecoveries = 0;
    let mediaRecoveries = 0;
    let recoveryTimer: number | undefined;

    setLevels([]);
    setSelectedLevel(-1);
    setIsHls(false);
    setError(null);

    const cleanVideoSource = () => {
      video.removeAttribute("src");
      video.load();
    };

    const probe = new AbortController();
    const onVideoError = () => {
      if (hlsRef.current || disposed) return;
      setError("media");
      // Some earlier imports have an MP4 suffix but actually contain Flash Video.
      // Only probe headers after a failed native decode.
      if (!/\.mp4(?:$|[?#])/i.test(src)) return;
      void fetch(src, {
        method: "HEAD",
        signal: probe.signal,
        credentials: "omit",
      })
        .then((response) => {
          if (
            !disposed &&
            response.headers.get("content-type")?.includes("video/x-flv")
          )
            setError("legacy");
        })
        .catch(() => {
          /* Leave the native media error in place. */
        });
    };
    video.addEventListener("error", onVideoError);

    const attachNativeHls = () => {
      setIsHls(true);
      setLevels([]);
      setSelectedLevel(-1);
      setError(null);
      video.src = src;
      video.load();
    };

    const isM3u8 = src.split("?")[0].toLowerCase().endsWith(".m3u8");
    if (!isM3u8) {
      video.src = src;
      video.load();
    } else {
      void import("hls.js")
        .then(({ default: HlsModule }) => {
          if (disposed) return;

          if (!HlsModule.isSupported()) {
            if (video.canPlayType("application/vnd.apple.mpegurl")) {
              attachNativeHls();
            } else {
              setError("unsupported");
            }
            return;
          }

          const hls = new HlsModule({
            enableWorker: true,
            backBufferLength: 90,
            maxBufferLength: 60,
            manifestLoadingMaxRetry: 4,
            levelLoadingMaxRetry: 4,
            fragLoadingMaxRetry: 6,
            appendErrorMaxRetry: 5,
            nudgeMaxRetry: 5,
          });
          hlsRef.current = hls;

          hls.on(HlsModule.Events.MEDIA_ATTACHED, () => {
            if (!disposed) hls.loadSource(src);
          });

          hls.on(HlsModule.Events.MANIFEST_PARSED, () => {
            if (disposed) return;
            networkRecoveries = 0;
            mediaRecoveries = 0;
            setError(null);
            setIsHls(true);
            setLevels(
              hls.levels.map((level, index) => ({
                index,
                height: level.height,
                bitrate: level.bitrate,
              })),
            );
          });

          hls.on(HlsModule.Events.ERROR, (_event, data) => {
            if (disposed || !data.fatal) return;

            console.warn("HLS fatal playback error", {
              type: data.type,
              details: data.details,
              responseCode: data.response?.code,
            });

            if (data.type === HlsModule.ErrorTypes.NETWORK_ERROR) {
              if (networkRecoveries < MAX_FATAL_NETWORK_RECOVERIES) {
                const delay = Math.min(1000 * 2 ** networkRecoveries, 8000);
                networkRecoveries += 1;
                window.clearTimeout(recoveryTimer);
                recoveryTimer = window.setTimeout(() => {
                  if (!disposed) hls.startLoad();
                }, delay);
                return;
              }
              setError("network");
              return;
            }

            if (data.type === HlsModule.ErrorTypes.MEDIA_ERROR) {
              if (mediaRecoveries < MAX_FATAL_MEDIA_RECOVERIES) {
                mediaRecoveries += 1;
                if (mediaRecoveries === 2) hls.swapAudioCodec();
                hls.recoverMediaError();
                return;
              }
              setError("media");
              return;
            }

            if (video.canPlayType("application/vnd.apple.mpegurl")) {
              hls.destroy();
              hlsRef.current = null;
              attachNativeHls();
            } else {
              setError("media");
            }
          });

          hls.attachMedia(video);
        })
        .catch((importError) => {
          if (disposed) return;
          console.error("Could not load the HLS player", importError);
          setError("network");
        });
    }

    return () => {
      disposed = true;
      probe.abort();
      window.clearTimeout(recoveryTimer);
      video.removeEventListener("error", onVideoError);
      hlsRef.current?.destroy();
      hlsRef.current = null;
      cleanVideoSource();
    };
  }, [videoRef, src, retryVersion]);

  const setLevel = useCallback((index: number) => {
    setSelectedLevel(index);
    if (hlsRef.current) hlsRef.current.currentLevel = index;
  }, []);

  const retry = useCallback(() => {
    setError(null);
    setRetryVersion((version) => version + 1);
  }, []);

  return { levels, selectedLevel, setLevel, isHls, error, retry };
}
