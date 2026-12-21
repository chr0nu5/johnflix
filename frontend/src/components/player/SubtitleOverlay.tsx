interface SubtitleOverlayProps {
  text: string;
  /** Legacy offsets: 172px above the visible controls, 40px otherwise. */
  controlsVisible: boolean;
}

/** Custom subtitle rendering (the native ::cue pipeline is never used). */
export function SubtitleOverlay({ text, controlsVisible }: SubtitleOverlayProps) {
  if (!text) return null;

  return (
    <div
      className="pointer-events-none absolute inset-x-0 z-20 flex justify-center px-6 transition-[bottom] duration-300 ease-out"
      style={{ bottom: controlsVisible ? 172 : 40 }}
    >
      <div className="max-w-[82%] rounded-xl bg-black/55 px-5 py-2 text-center backdrop-blur-[3px] md:max-w-[70%]">
        {text.split("\n").map((line, index) => (
          <span
            key={index}
            className="block text-[clamp(1.05rem,2.3vw,1.7rem)] leading-snug font-medium text-white"
            style={{ textShadow: "0 2px 8px rgba(0,0,0,0.9)" }}
          >
            {line}
          </span>
        ))}
      </div>
    </div>
  );
}
