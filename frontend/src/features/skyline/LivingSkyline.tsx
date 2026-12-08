import type { RefObject } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import {
  getCelestialBody,
  getSkyPhase,
  getSkyPhaseVisual,
  HORIZONTAL_SKY_STARS,
} from "./celestial";
import { PixelMoon, PixelSun } from "./skyPrimitives";

interface LivingSkylineProps {
  minutesOfDay: number;
  compact: boolean;
  onToggleCompact: () => void;
  sillRef: RefObject<HTMLDivElement | null>;
}

export function LivingSkyline({
  minutesOfDay,
  compact,
  onToggleCompact,
  sillRef,
}: LivingSkylineProps) {
  const phase = getSkyPhase(minutesOfDay);
  const visual = getSkyPhaseVisual(phase);
  const body = getCelestialBody(minutesOfDay);

  if (compact) {
    return (
      <div
        ref={sillRef}
        data-perch="skyline_ledge"
        className="relative w-full overflow-hidden border-b border-border-default flex items-center justify-between px-3 select-none shrink-0"
        style={{
          height: "var(--space-skyline-compact-height)",
          background: visual.gradient,
          zIndex: "var(--z-skyline)",
        }}
      >
        <div
          className="absolute inset-0 pointer-events-none"
          style={{
            background: "linear-gradient(90deg, rgba(25,21,20,0.68) 0%, rgba(25,21,20,0.35) 50%, rgba(25,21,20,0.68) 100%)",
          }}
        />
        <div className="relative flex items-center gap-2">
          <span
            className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-medium tracking-[0.02em] border border-border-subtle text-ink-primary"
            style={{ backgroundColor: "rgba(25, 21, 20, 0.72)" }}
          >
            {visual.label}
          </span>
          <span className="text-[11px] text-ink-secondary">Compact window</span>
        </div>
        <button
          type="button"
          onClick={onToggleCompact}
          className="relative h-6 px-2 rounded-[4px] border border-border-strong bg-surface/90 text-ink-primary hover:bg-hover active:scale-[0.98] text-[11px] font-medium flex items-center gap-1 cursor-pointer"
          aria-label="Expand skyline window"
        >
          <span>Expand sky</span>
          <ChevronDown className="w-3 h-3" />
        </button>
      </div>
    );
  }

  return (
    <div
      className="relative w-full overflow-hidden border-b border-border-default select-none shrink-0"
      style={{
        height: "var(--space-skyline-height)",
        background: visual.gradient,
        zIndex: "var(--z-skyline)",
      }}
      aria-label={`Living city window, ${visual.label}`}
    >
      <div
        className="absolute inset-0 pointer-events-none opacity-20"
        style={{
          backgroundImage:
            "repeating-linear-gradient(0deg, transparent 0px, transparent 2px, rgba(25, 21, 20, 0.14) 2px, rgba(25, 21, 20, 0.14) 4px)",
        }}
      />

      {visual.starOpacity > 0 && (
        <div
          className="absolute inset-0 pointer-events-none transition-opacity duration-[300ms]"
          style={{ opacity: visual.starOpacity }}
        >
          {HORIZONTAL_SKY_STARS.map((star, idx) => (
            <span
              key={idx}
              className="absolute bg-ink-primary sky-star-twinkle"
              style={{
                left: `${star.x}%`,
                top: `${star.y}px`,
                width: `${star.size}px`,
                height: `${star.size}px`,
                animationDelay: star.delay,
              }}
            />
          ))}
        </div>
      )}

      <div
        className="absolute pointer-events-none -translate-x-1/2 -translate-y-1/2 transition-[left,top] duration-[300ms]"
        style={{
          left: `${body.xPercent}%`,
          top: `${body.yPercent}%`,
        }}
      >
        {body.kind === "sun" ? (
          <PixelSun warm={phase === "golden_hour" || phase === "morning"} />
        ) : (
          <PixelMoon />
        )}
      </div>

      <div
        className="absolute inset-x-0 top-[8px] h-[48px] pointer-events-none pixelated sky-clouds-drift transition-opacity duration-[300ms]"
        style={{
          backgroundImage: "url(/assets/skyline/clouds.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "480px 48px",
          opacity: visual.cloudOpacity,
          filter: visual.cloudFilter,
        }}
      />

      <div
        className="absolute inset-0 pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/midground.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "bottom left",
          backgroundSize: "1120px 128px",
          opacity: phase === "night" ? 0.82 : 0.94,
        }}
      />

      <div
        className="absolute inset-0 pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/foreground.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "bottom left",
          backgroundSize: "1280px 128px",
        }}
      />

      <div
        className="absolute inset-0 pointer-events-none pixelated transition-opacity duration-[300ms]"
        style={{
          backgroundImage: "url(/assets/skyline/windows.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "bottom left",
          backgroundSize: "1280px 128px",
          opacity: visual.windowGlowOpacity,
        }}
      />

      <div
        className="absolute left-0 top-0 bottom-0 w-[24px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_frame_left.png)",
          backgroundRepeat: "no-repeat",
          backgroundSize: "24px 128px",
        }}
      />

      <div
        className="absolute right-0 top-0 bottom-0 w-[24px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_frame_right.png)",
          backgroundRepeat: "no-repeat",
          backgroundSize: "24px 128px",
        }}
      />

      <div
        ref={sillRef}
        data-perch="skyline_ledge"
        className="absolute inset-x-0 bottom-0 h-[14px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_sill.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "64px 14px",
        }}
      />

      <div className="absolute top-2 right-8 flex items-center gap-1.5">
        <span
          className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-medium tracking-[0.02em] text-ink-primary border border-border-subtle"
          style={{ backgroundColor: "rgba(25, 21, 20, 0.72)" }}
        >
          {visual.label}
        </span>
        <button
          type="button"
          onClick={onToggleCompact}
          title="Collapse window to compact bar"
          aria-label="Collapse skyline window"
          className="w-6 h-6 rounded-[4px] border border-border-subtle text-ink-secondary hover:text-ink-primary hover:border-border-strong active:scale-[0.98] flex items-center justify-center transition-colors cursor-pointer"
          style={{ backgroundColor: "rgba(25, 21, 20, 0.72)" }}
        >
          <ChevronUp className="w-3.5 h-3.5" />
        </button>
      </div>
    </div>
  );
}
