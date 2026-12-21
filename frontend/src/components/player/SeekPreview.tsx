import { useEffect, useRef, useState } from "react";
import { economize } from "../Clip";

// Shared contract with core.storyboards. Each tile covers 1/20 of the timeline.
const cols = 5,
  rows = 4,
  count = cols * rows;
const order = [
  0, 10, 5, 15, 19, 2, 7, 12, 17, 4, 9, 14, 1, 3, 6, 8, 11, 13, 16, 18,
];

export function SeekPreview({
  src,
  sheet,
  duration,
  time,
}: {
  src?: string | null;
  sheet?: string | null;
  duration: number;
  time?: number;
}) {
  const target =
    time == null || duration <= 0
      ? -1
      : Math.min(count - 1, Math.max(0, Math.floor((time * count) / duration)));
  const canvas = useRef<HTMLCanvasElement>(null);
  const request = useRef<(index: number) => void>(() => {});
  const [failed, fail] = useState(false);
  const [loaded, load] = useState(false);
  const sprite = failed ? null : sheet;
  useEffect(() => {
    fail(false);
    load(false);
    if (!sheet) return;
    const image = new Image();
    image.onload = () => load(true);
    image.onerror = () => fail(true);
    image.src = sheet;
    return () => {
      image.onload = image.onerror = null;
    };
  }, [sheet]);

  useEffect(() => {
    if (sprite || !src || !Number.isFinite(duration) || duration <= 0) return;
    // Cache only scaled canvases. Drawing (without pixel readback) works cross-origin.
    const video = document.createElement("video");
    video.muted = true;
    video.playsInline = true;
    video.preload = "metadata";
    const frames = new Map<number, HTMLCanvasElement>();
    let desired = -1,
      seeking = -1,
      timer = 0,
      stopped = false;
    const stream = /\.m3u8(?:$|\?|#)/i.test(src);
    let hls: import("hls.js").default | undefined;
    let opening = false;
    // Legacy HLS is only opened on an actual hover. A single low bitrate
    // fragment is enough. Avoid a second adaptive stream during playback.
    const openStream = async () => {
      if (opening) return;
      opening = true;
      try {
        const { default: Hls } = await import("hls.js");
        if (stopped) return;
        if (!Hls.isSupported()) return release();
        hls = new Hls({
          autoStartLoad: false,
          startLevel: 0,
          maxBufferLength: 1,
          maxMaxBufferLength: 4,
          backBufferLength: 0,
        });
        hls.on(Hls.Events.ERROR, (_, e) => {
          if (e.fatal) release();
        });
        hls.on(Hls.Events.MANIFEST_PARSED, () => {
          if (stopped || !hls) return;
          hls.autoLevelCapping = 0;
          hls.startLoad(((Math.max(desired, 0) + 0.5) * duration) / count);
        });
        hls.loadSource(src!);
        hls.attachMedia(video);
      } catch {
        release();
      }
    };
    const draw = () => {
      if (desired < 0 || !canvas.current || !frames.size) return;
      const closest = [...frames.keys()].reduce((a, b) =>
        Math.abs(a - desired) < Math.abs(b - desired) ? a : b,
      );
      canvas.current.getContext("2d")?.drawImage(frames.get(closest)!, 0, 0);
      canvas.current.style.opacity = closest === desired ? "1" : ".62";
    };
    const later = (ms: number) => {
      clearTimeout(timer);
      timer = window.setTimeout(next, ms);
    };
    function next() {
      if (stopped || seeking >= 0 || frames.size === count) return;
      const priority = desired >= 0 && !frames.has(desired);
      if (!priority && (economize() || stream)) return;
      const main =
        document.querySelector<HTMLVideoElement>(".projector > video");
      if (document.hidden || (!priority && main && main.readyState < 3)) {
        later(2500);
        return;
      }
      if (!video.src) {
        if (stream && !video.canPlayType("application/vnd.apple.mpegurl"))
          void openStream();
        else video.src = src!;
        return;
      }
      if (video.readyState < 1) return;
      const index = priority ? desired : order.find((i) => !frames.has(i));
      if (index === undefined) return;
      seeking = index;
      const at = ((index + 0.5) * duration) / count;
      if (hls && !hls.loadingEnabled) hls.startLoad(at);
      video.currentTime = at;
    }
    video.onloadedmetadata = next;
    video.onseeked = () => {
      if (seeking < 0 || stopped) return;
      hls?.stopLoad();
      const tile = document.createElement("canvas");
      tile.width = 208;
      tile.height = 117;
      const scale = Math.max(208 / video.videoWidth, 117 / video.videoHeight);
      const w = video.videoWidth * scale,
        h = video.videoHeight * scale;
      if (Number.isFinite(w + h)) {
        tile
          .getContext("2d")
          ?.drawImage(video, (208 - w) / 2, (117 - h) / 2, w, h);
        frames.set(seeking, tile);
      }
      seeking = -1;
      draw();
      if (frames.size === count) {
        release();
        return;
      }
      later(desired >= 0 && !frames.has(desired) ? 0 : 1800);
    };
    function release() {
      stopped = true;
      clearTimeout(timer);
      video.onseeked = video.onloadedmetadata = video.onerror = null;
      hls?.destroy();
      hls = undefined;
      video.removeAttribute("src");
      video.load();
    }
    video.onerror = release;
    request.current = (index) => {
      desired = index;
      draw();
      if (index >= 0 && !frames.has(index)) later(60);
    };
    later(2200);
    return () => {
      release();
      frames.clear();
      request.current = () => {};
    };
  }, [src, sprite, duration]);

  useEffect(() => {
    request.current(target);
  }, [target, src, sprite, duration]);
  if (!sprite && !src) return null;
  return (
    <div
      className="seek-tile"
      aria-hidden="true"
      style={
        loaded && sprite && target >= 0
          ? {
              backgroundImage: `url("${sprite}")`,
              backgroundSize: `${cols * 100}% ${rows * 100}%`,
              backgroundPosition: `${((target % cols) * 100) / (cols - 1)}% ${(Math.floor(target / cols) * 100) / (rows - 1)}%`,
            }
          : undefined
      }
    >
      {!sprite && <canvas ref={canvas} width={208} height={117} />}
    </div>
  );
}
