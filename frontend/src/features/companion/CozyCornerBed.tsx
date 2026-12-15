import type { CSSProperties, Ref } from "react";
import { CompanionSprite } from "./CompanionSprite";
import {
  COMPANION_DISPLAY_SCALE,
  type CompanionManifest,
  type CompanionStateName,
  getStateFrameSize,
} from "./types";

const CUSHION_SIZE_PX = 96;
const CUSHION_SURFACE_RATIO = 0.56;

export interface CozyCornerBedProps {
  lampOn: boolean;
  showLampGlow?: boolean;
  cushionRef?: Ref<HTMLDivElement>;
  manifest?: CompanionManifest | null;
  companionState?: CompanionStateName;
  companionFlipX?: boolean;
  companionScale?: number;
  onCompanionComplete?: () => void;
  className?: string;
  style?: CSSProperties;
}

export function CozyCornerBed({
  lampOn,
  showLampGlow = true,
  cushionRef,
  manifest = null,
  companionState = "idle",
  companionFlipX = false,
  companionScale = COMPANION_DISPLAY_SCALE,
  onCompanionComplete,
  className = "",
  style,
}: CozyCornerBedProps) {
  const spriteSize = manifest
    ? getStateFrameSize(manifest, companionState, companionScale)
    : null;
  const spriteBaselineY = manifest ? Math.round(manifest.baseline_y * companionScale) : 90;
  const spriteLeftPx = spriteSize
    ? Math.round((CUSHION_SIZE_PX - spriteSize.widthPx) / 2)
    : 0;
  const spriteTopOffsetPx = Math.round(CUSHION_SIZE_PX * CUSHION_SURFACE_RATIO) - spriteBaselineY;
  const extraTopPx = manifest ? Math.max(0, -spriteTopOffsetPx) : 0;

  return (
    <div
      className={`flex items-end gap-0 select-none ${className}`.trim()}
      style={style}
      aria-hidden="true"
    >
      <div
        className="relative flex items-end gap-0"
        style={extraTopPx > 0 ? { paddingTop: `${extraTopPx}px` } : undefined}
      >
        {lampOn && showLampGlow && (
          <div
            className="pointer-events-none absolute -inset-x-12 -top-14 -bottom-4 z-0"
            style={{
              background:
                "radial-gradient(ellipse closest-side at 66% 52%, rgba(232, 168, 73, 0.24) 0%, rgba(226, 137, 94, 0.10) 42%, rgba(226, 137, 94, 0) 100%)",
            }}
          />
        )}
        <div
          ref={cushionRef}
          data-perch="cozy_corner"
          className="relative z-[1] pixelated shrink-0"
          style={{
            width: `${CUSHION_SIZE_PX}px`,
            height: `${CUSHION_SIZE_PX}px`,
            backgroundImage: "url(/assets/props/cozy_cushion.png)",
            backgroundSize: `${CUSHION_SIZE_PX}px ${CUSHION_SIZE_PX}px`,
            backgroundRepeat: "no-repeat",
          }}
        />
        <div
          className="relative z-[2] pixelated shrink-0 -ml-5"
          style={{
            width: `${CUSHION_SIZE_PX}px`,
            height: `${CUSHION_SIZE_PX}px`,
            backgroundImage: `url(/assets/props/${lampOn ? "desk_lamp_on.png" : "desk_lamp_off.png"})`,
            backgroundSize: `${CUSHION_SIZE_PX}px ${CUSHION_SIZE_PX}px`,
            backgroundRepeat: "no-repeat",
          }}
        />
        {manifest && (
          <div
            className="pointer-events-none absolute z-[3]"
            style={{
              left: `${spriteLeftPx}px`,
              top: `${extraTopPx + spriteTopOffsetPx}px`,
            }}
          >
            <CompanionSprite
              manifest={manifest}
              state={companionState}
              flipX={companionFlipX}
              scale={companionScale}
              onComplete={onCompanionComplete}
            />
          </div>
        )}
      </div>
    </div>
  );
}
