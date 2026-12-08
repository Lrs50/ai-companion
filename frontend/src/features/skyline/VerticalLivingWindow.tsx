import { PanelRightClose } from "lucide-react";
import {
  getCelestialBody,
  getSkyPhase,
  getSkyPhaseVisual,
  VERTICAL_SKY_STARS,
} from "./celestial";
import { PixelMoon, PixelSun } from "./skyPrimitives";

export interface VerticalLivingWindowProps {
  minutesOfDay: number;
  onCollapse?: () => void;
  className?: string;
}

export function VerticalLivingWindow({
  minutesOfDay,
  onCollapse,
  className = "",
}: VerticalLivingWindowProps) {
  const phase = getSkyPhase(minutesOfDay);
  const visual = getSkyPhaseVisual(phase);
  const body = getCelestialBody(minutesOfDay);

  const clampedX = Math.max(20, Math.min(80, body.xPercent));
  const clampedY = Math.max(12, Math.min(58, body.yPercent * 0.78));

  return (
    <div
      className={`relative w-full h-full overflow-hidden select-none border border-[#0f0c0b] ${className}`.trim()}
      style={{ background: visual.gradient }}
      aria-label={`Living apartment window, ${visual.label}`}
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
          {VERTICAL_SKY_STARS.map((star, idx) => (
            <span
              key={idx}
              className="absolute bg-ink-primary sky-star-twinkle"
              style={{
                left: `${star.x}%`,
                top: `${star.y}%`,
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
          left: `${clampedX}%`,
          top: `${clampedY}%`,
        }}
      >
        {body.kind === "sun" ? (
          <PixelSun warm={phase === "golden_hour" || phase === "morning"} />
        ) : (
          <PixelMoon />
        )}
      </div>

      <div
        className="absolute inset-x-0 top-[10%] h-[48px] pointer-events-none pixelated sky-clouds-drift transition-opacity duration-[300ms]"
        style={{
          backgroundImage: "url(/assets/skyline/clouds.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "480px 48px",
          opacity: visual.cloudOpacity,
          filter: visual.cloudFilter,
        }}
      />

      <div
        className="absolute inset-x-0 top-[25%] h-[48px] pointer-events-none pixelated sky-clouds-drift transition-opacity duration-[300ms]"
        style={{
          backgroundImage: "url(/assets/skyline/clouds.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "480px 48px",
          animationDelay: "-42s",
          opacity: visual.cloudOpacity * 0.62,
          filter: visual.cloudFilter,
        }}
      />

      <div
        className="absolute inset-x-0 bottom-[10px] h-[128px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/midground.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "-430px bottom",
          backgroundSize: "1120px 128px",
          opacity: phase === "night" ? 0.82 : 0.94,
        }}
      />

      <div
        className="absolute inset-x-0 bottom-[10px] h-[128px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/foreground.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "-490px bottom",
          backgroundSize: "1280px 128px",
        }}
      />

      <div
        className="absolute inset-x-0 bottom-[10px] h-[128px] pointer-events-none pixelated transition-opacity duration-[300ms]"
        style={{
          backgroundImage: "url(/assets/skyline/windows.png)",
          backgroundRepeat: "repeat-x",
          backgroundPosition: "-490px bottom",
          backgroundSize: "1280px 128px",
          opacity: visual.windowGlowOpacity,
        }}
      />

      <div
        className="absolute inset-x-[20px] top-[44%] h-[11px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_sill.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "64px 14px",
        }}
      >
        <div
          className="absolute left-1/2 -top-[4px] -translate-x-1/2 w-[12px] h-[5px] bg-[#2a1a12] flex items-center justify-center"
          aria-hidden="true"
        >
          <span className="w-[8px] h-[3px] bg-accent block" />
        </div>
      </div>

      <div
        className="absolute inset-x-0 top-0 h-[14px] pointer-events-none pixelated scale-y-[-1]"
        style={{
          backgroundImage: "url(/assets/skyline/window_sill.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "64px 14px",
        }}
      />

      <div
        className="absolute left-0 top-0 bottom-0 w-[24px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_frame_left.png)",
          backgroundRepeat: "repeat-y",
          backgroundSize: "24px 128px",
        }}
      />

      <div
        className="absolute right-0 top-0 bottom-0 w-[24px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_frame_right.png)",
          backgroundRepeat: "repeat-y",
          backgroundSize: "24px 128px",
        }}
      />

      <div
        className="absolute inset-x-0 bottom-0 h-[14px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_sill.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "64px 14px",
        }}
      />

      <div className="absolute top-[20px] right-[30px] flex items-center gap-1.5">
        <span
          className="px-1.5 py-0.5 rounded-[2px] text-[11px] font-medium tracking-[0.02em] text-ink-primary border border-border-subtle pointer-events-none"
          style={{ backgroundColor: "rgba(25, 21, 20, 0.74)" }}
        >
          {visual.label}
        </span>
        {onCollapse && (
          <button
            type="button"
            onClick={onCollapse}
            title="Hide window panel"
            aria-label="Hide window panel"
            className="w-6 h-6 rounded-[4px] border border-border-subtle text-ink-secondary hover:text-ink-primary hover:border-border-strong active:scale-[0.98] flex items-center justify-center transition-colors cursor-pointer"
            style={{ backgroundColor: "rgba(25, 21, 20, 0.74)" }}
          >
            <PanelRightClose className="w-3.5 h-3.5" />
          </button>
        )}
      </div>
    </div>
  );
}
