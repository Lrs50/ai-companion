import { useEffect, useState } from "react";
import {
  COMPANION_DISPLAY_SCALE,
  type CompanionManifest,
  type CompanionStateName,
  getStateFrameSize,
} from "./types";

interface Keyframe {
  frame: number;
  ms: number;
}

interface CompanionSpriteProps {
  manifest: CompanionManifest;
  state: CompanionStateName;
  flipX?: boolean;
  scale?: number;
  forcedFrame?: number | null;
  onComplete?: () => void;
  className?: string;
}

function buildTimeline(state: CompanionStateName, frames: number, fps: number): Keyframe[] {
  switch (state) {
    case "idle_stretch":
      return [
        { frame: 0, ms: 140 },
        { frame: 1, ms: 180 },
        { frame: 2, ms: 420 },
        { frame: 3, ms: 620 },
        { frame: 4, ms: 240 },
        { frame: 5, ms: 180 },
      ];
    case "idle_groom":
      return [
        { frame: 0, ms: 150 },
        { frame: 1, ms: 180 },
        { frame: 2, ms: 210 },
        { frame: 3, ms: 230 },
        { frame: 4, ms: 210 },
        { frame: 2, ms: 210 },
        { frame: 3, ms: 240 },
        { frame: 4, ms: 210 },
        { frame: 5, ms: 200 },
      ];
    case "idle_play":
      return [
        { frame: 0, ms: 140 },
        { frame: 1, ms: 160 },
        { frame: 2, ms: 180 },
        { frame: 3, ms: 260 },
        { frame: 2, ms: 150 },
        { frame: 3, ms: 230 },
        { frame: 4, ms: 180 },
        { frame: 5, ms: 180 },
      ];
    case "walking":
      return Array.from({ length: frames }, (_, idx) => ({ frame: idx, ms: 145 }));
    case "watching_city":
      return [
        { frame: 0, ms: 520 },
        { frame: 1, ms: 480 },
        { frame: 2, ms: 500 },
        { frame: 3, ms: 560 },
        { frame: 2, ms: 480 },
        { frame: 1, ms: 480 },
      ];
    case "sleeping":
      return [
        { frame: 0, ms: 1100 },
        { frame: 1, ms: 520 },
        { frame: 2, ms: 520 },
        { frame: 3, ms: 580 },
      ];
    case "landing":
      return [
        { frame: 1, ms: 100 },
        { frame: 2, ms: 120 },
        { frame: 3, ms: 140 },
      ];
    case "happy":
      return [
        { frame: 0, ms: 180 },
        { frame: 1, ms: 200 },
        { frame: 2, ms: 420 },
        { frame: 3, ms: 220 },
      ];
    case "alert":
      return [
        { frame: 0, ms: 110 },
        { frame: 1, ms: 140 },
        { frame: 2, ms: 360 },
        { frame: 3, ms: 320 },
      ];
    case "grabbed":
      return [
        { frame: 0, ms: 190 },
        { frame: 1, ms: 170 },
        { frame: 2, ms: 170 },
        { frame: 3, ms: 190 },
        { frame: 2, ms: 170 },
        { frame: 1, ms: 170 },
      ];
    default: {
      const step = Math.max(80, Math.round(1000 / Math.max(1, fps)));
      return Array.from({ length: frames }, (_, idx) => ({ frame: idx, ms: step }));
    }
  }
}

export function CompanionSprite({
  manifest,
  state,
  flipX = false,
  scale = COMPANION_DISPLAY_SCALE,
  forcedFrame = null,
  onComplete,
  className = "",
}: CompanionSpriteProps) {
  const def = manifest.states[state] ?? manifest.states.idle;
  const [frame, setFrame] = useState(0);
  const [reducedMotion, setReducedMotion] = useState(false);

  useEffect(() => {
    const query = window.matchMedia("(prefers-reduced-motion: reduce)");
    setReducedMotion(query.matches);
    const handler = (event: MediaQueryListEvent) => setReducedMotion(event.matches);
    query.addEventListener("change", handler);
    return () => query.removeEventListener("change", handler);
  }, []);

  useEffect(() => {
    if (forcedFrame !== null) {
      setFrame(Math.max(0, Math.min(forcedFrame, def.frames - 1)));
      return;
    }

    if (reducedMotion || def.frames <= 1) {
      setFrame(0);
      return;
    }

    let cancelled = false;
    let timerId = 0;

    if (state === "idle") {
      let nextBlinkAt = Date.now() + 5500 + Math.random() * 6500;

      const playSequence = (steps: Keyframe[], index: number, done: () => void) => {
        if (cancelled) {
          return;
        }
        const current = steps[index];
        if (!current) {
          done();
          return;
        }
        setFrame(current.frame);
        timerId = window.setTimeout(() => playSequence(steps, index + 1, done), current.ms);
      };

      const runIdleCycle = () => {
        if (cancelled) {
          return;
        }
        const now = Date.now();
        if (now >= nextBlinkAt) {
          nextBlinkAt = now + 5500 + Math.random() * 6500;
          const doubleBlink = Math.random() < 0.2;
          const blinkSteps: Keyframe[] = doubleBlink
            ? [
                { frame: 3, ms: 105 },
                { frame: 4, ms: 130 },
                { frame: 5, ms: 105 },
                { frame: 0, ms: 220 },
                { frame: 3, ms: 105 },
                { frame: 4, ms: 120 },
                { frame: 5, ms: 105 },
                { frame: 0, ms: 900 + Math.random() * 1400 },
              ]
            : [
                { frame: 3, ms: 110 },
                { frame: 4, ms: 140 },
                { frame: 5, ms: 110 },
                { frame: 0, ms: 1000 + Math.random() * 1600 },
              ];
          playSequence(blinkSteps, 0, runIdleCycle);
          return;
        }

        const shouldSway = Math.random() < 0.55;
        if (shouldSway) {
          playSequence(
            [
              { frame: 1, ms: 260 },
              { frame: 2, ms: 340 },
              { frame: 1, ms: 260 },
              { frame: 0, ms: 1100 + Math.random() * 1600 },
            ],
            0,
            runIdleCycle,
          );
          return;
        }

        setFrame(0);
        timerId = window.setTimeout(runIdleCycle, 1100 + Math.random() * 1500);
      };

      setFrame(0);
      timerId = window.setTimeout(runIdleCycle, 900 + Math.random() * 1200);
      return () => {
        cancelled = true;
        window.clearTimeout(timerId);
      };
    }

    const timeline = buildTimeline(state, def.frames, def.fps);
    let stepIndex = 0;

    const advance = () => {
      if (cancelled) {
        return;
      }
      const step = timeline[stepIndex];
      if (!step) {
        return;
      }
      setFrame(Math.min(step.frame, def.frames - 1));
      timerId = window.setTimeout(() => {
        stepIndex += 1;
        if (stepIndex >= timeline.length) {
          if (def.loop) {
            stepIndex = 0;
            advance();
          } else {
            onComplete?.();
          }
        } else {
          advance();
        }
      }, step.ms);
    };

    advance();
    return () => {
      cancelled = true;
      window.clearTimeout(timerId);
    };
  }, [state, def.frames, def.fps, def.loop, reducedMotion, forcedFrame, onComplete]);

  const { widthPx, heightPx } = getStateFrameSize(manifest, state, scale);
  const stripWidthPx = def.frames * widthPx;
  const activeFrame = forcedFrame !== null ? forcedFrame : frame;
  const offsetPx = -(Math.max(0, Math.min(activeFrame, def.frames - 1)) * widthPx);

  return (
    <div
      aria-hidden="true"
      className={`pixelated shrink-0 select-none ${className}`}
      style={{
        width: `${widthPx}px`,
        height: `${heightPx}px`,
        backgroundImage: `url(/api/companions/${manifest.id}/assets/${def.sprite})`,
        backgroundPosition: `${offsetPx}px 0px`,
        backgroundSize: `${stripWidthPx}px ${heightPx}px`,
        backgroundRepeat: "no-repeat",
        transform: flipX ? "scaleX(-1)" : undefined,
      }}
    />
  );
}
