import {
  motion,
  useMotionValue,
  useReducedMotion,
  useSpring,
  useTransform,
} from "motion/react";
import { ReactNode, useRef } from "react";

/**
 * tvOS-style 3D tilt: the card leans toward the pointer with a moving
 * specular highlight, on springs so it feels physical. Transform-only
 * (no layout), disabled for reduced motion and touch-first devices.
 */
export function Tilt({
  children,
  max = 7,
  className = "",
}: {
  children: ReactNode;
  /** Max tilt in degrees. */
  max?: number;
  className?: string;
}) {
  const reduce = useReducedMotion();
  const ref = useRef<HTMLDivElement>(null);

  const px = useMotionValue(0.5);
  const py = useMotionValue(0.5);
  const sx = useSpring(px, { stiffness: 260, damping: 22 });
  const sy = useSpring(py, { stiffness: 260, damping: 22 });

  const rotateY = useTransform(sx, [0, 1], [-max, max]);
  const rotateX = useTransform(sy, [0, 1], [max, -max]);
  const glareX = useTransform(sx, [0, 1], ["12%", "88%"]);
  const glareY = useTransform(sy, [0, 1], ["10%", "90%"]);
  const glareOpacity = useMotionValue(0);

  if (reduce) {
    return <div className={className}>{children}</div>;
  }

  return (
    <motion.div
      ref={ref}
      className={className}
      style={{
        rotateX,
        rotateY,
        transformPerspective: 900,
        transformStyle: "preserve-3d",
      }}
      onPointerMove={(event) => {
        if (event.pointerType === "touch") return;
        const rect = ref.current?.getBoundingClientRect();
        if (!rect) return;
        px.set((event.clientX - rect.left) / rect.width);
        py.set((event.clientY - rect.top) / rect.height);
        glareOpacity.set(1);
      }}
      onPointerLeave={() => {
        px.set(0.5);
        py.set(0.5);
        glareOpacity.set(0);
      }}
    >
      {children}
      {/* Specular highlight riding the pointer */}
      <motion.div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 rounded-[inherit]"
        style={{
          opacity: glareOpacity,
          background: useTransform(
            [glareX, glareY],
            ([x, y]) =>
              `radial-gradient(280px circle at ${x} ${y}, rgb(237 239 247 / 0.14), transparent 60%)`,
          ),
          transition: "opacity 0.3s ease",
        }}
      />
    </motion.div>
  );
}
