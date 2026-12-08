import { CompanionSprite } from "../companion/CompanionSprite";
import {
  COMPANION_DISPLAY_SCALE,
  type CompanionManifest,
  type CompanionStateName,
  getStateFrameSize,
} from "../companion/types";
import { formatMinutesHHMM } from "../skyline/celestial";

const CUSHION_SIZE_PX = 96;
const CUSHION_SURFACE_RATIO = 0.56;
const MUG_WIDTH_PX = 36;
const MUG_HEIGHT_PX = 26;

export interface CatWindowDeskProps {
  manifest: CompanionManifest | null;
  companionState: CompanionStateName;
  minutesOfDay: number;
  lampOn: boolean;
  onToggleLamp: () => void;
}

export function CatWindowDesk({
  manifest,
  companionState,
  minutesOfDay,
  lampOn,
  onToggleLamp,
}: CatWindowDeskProps) {
  const spriteSize = manifest
    ? getStateFrameSize(manifest, companionState, COMPANION_DISPLAY_SCALE)
    : null;
  const spriteBaselineY = manifest
    ? Math.round(manifest.baseline_y * COMPANION_DISPLAY_SCALE)
    : 90;
  const spriteLeftPx = spriteSize
    ? Math.round((CUSHION_SIZE_PX - spriteSize.widthPx) / 2)
    : 0;
  const spriteTopOffsetPx =
    Math.round(CUSHION_SIZE_PX * CUSHION_SURFACE_RATIO) - spriteBaselineY;

  const formattedTime = formatMinutesHHMM(minutesOfDay);
  const [hoursStr, minutesStr] = formattedTime.split(":");

  return (
    <div
      className="relative w-full h-[142px] shrink-0 select-none overflow-hidden bg-[#1c1716]"
      aria-label={`${manifest?.name ?? "Nebi"}'s desk corner`}
    >
      <div
        className="absolute inset-x-0 bottom-[22px] h-[52px] pointer-events-none"
        style={{
          backgroundColor: "#66422c",
          borderTop: "2px solid #9a6c48",
          backgroundImage:
            "repeating-linear-gradient(180deg, transparent 0px, transparent 13px, rgba(42, 24, 16, 0.28) 13px, rgba(42, 24, 16, 0.28) 14px)",
        }}
      />

      <div
        className="absolute inset-x-0 bottom-[10px] h-[14px] pointer-events-none pixelated"
        style={{
          backgroundImage: "url(/assets/skyline/window_sill.png)",
          backgroundRepeat: "repeat-x",
          backgroundSize: "64px 14px",
        }}
      />

      <div
        className="absolute inset-x-0 bottom-0 h-[10px] pointer-events-none bg-[#151211]"
        style={{ borderTop: "2px solid #0e0b0a" }}
      />

      {lampOn && (
        <div
          className="pointer-events-none absolute inset-0 z-[1] transition-opacity duration-[300ms]"
          style={{
            background:
              "radial-gradient(circle at 82% 42%, rgba(232, 168, 73, 0.28) 0%, rgba(226, 137, 94, 0.11) 42%, transparent 74%)",
          }}
        />
      )}

      <div
        className="absolute left-[12px] bottom-[12px] z-[2]"
        style={{ width: `${CUSHION_SIZE_PX}px`, height: `${CUSHION_SIZE_PX}px` }}
      >
        <div
          className="w-full h-full pixelated"
          style={{
            backgroundImage: "url(/assets/props/cozy_cushion.png)",
            backgroundSize: `${CUSHION_SIZE_PX}px ${CUSHION_SIZE_PX}px`,
            backgroundRepeat: "no-repeat",
          }}
        />
        {manifest && (
          <div
            className="pointer-events-none absolute z-[3]"
            style={{
              left: `${spriteLeftPx}px`,
              top: `${spriteTopOffsetPx}px`,
            }}
          >
            <CompanionSprite
              manifest={manifest}
              state={companionState}
              flipX={true}
              scale={COMPANION_DISPLAY_SCALE}
            />
          </div>
        )}
      </div>

      <div
        className="absolute left-[113px] bottom-[30px] z-[2] pointer-events-none"
        style={{ width: `${MUG_WIDTH_PX}px`, height: `${MUG_HEIGHT_PX + 16}px` }}
        aria-hidden="true"
      >
        <span
          className="coffee-steam-wisp absolute left-[8px] top-[6px] w-[2px] h-[6px] bg-ink-primary/70"
          style={{ animationDelay: "0s" }}
        />
        <span
          className="coffee-steam-wisp absolute left-[14px] top-[3px] w-[2px] h-[7px] bg-ink-primary/65"
          style={{ animationDelay: "1.1s" }}
        />
        <span
          className="coffee-steam-wisp absolute left-[20px] top-[6px] w-[2px] h-[5px] bg-ink-primary/60"
          style={{ animationDelay: "2.2s" }}
        />
        <div
          className="absolute bottom-[-2px] left-[4px] w-[24px] h-[4px] rounded-full"
          style={{ backgroundColor: "rgba(32, 18, 12, 0.48)" }}
        />
        <img
          src="/assets/props/coffee_mug.png"
          alt=""
          width={MUG_WIDTH_PX}
          height={MUG_HEIGHT_PX}
          className="absolute bottom-0 left-0 pixelated"
          style={{ width: `${MUG_WIDTH_PX}px`, height: `${MUG_HEIGHT_PX}px` }}
        />
      </div>

      <div
        aria-label={`Desk clock showing ${formattedTime}`}
        className="absolute left-[160px] bottom-[52px] z-[2] pointer-events-none"
      >
        <div
          className="absolute -bottom-[2px] left-[2px] right-[2px] h-[4px] rounded-full"
          style={{ backgroundColor: "rgba(24, 14, 10, 0.56)" }}
          aria-hidden="true"
        />
        <div
          className="relative w-[58px] h-[25px] rounded-[2px] bg-[#2c1e18] border-2 border-[#140e0c] px-[3px] py-[2px] flex items-center justify-center"
          style={{
            boxShadow: "inset 0 2px 0 #4d352a",
          }}
        >
          <span
            className="absolute -top-[4px] left-[8px] w-[10px] h-[2px] bg-[#140e0c]"
            aria-hidden="true"
          />
          <span
            className="absolute -top-[4px] right-[8px] w-[6px] h-[2px] bg-[#140e0c]"
            aria-hidden="true"
          />
          <div className="w-full h-full rounded-[1px] bg-[#130f0e] border border-[#221916] flex items-center justify-center">
            <span
              className="font-mono tabular-nums text-[11px] font-bold tracking-[0.06em] text-accent leading-none"
              style={{
                textShadow: "0 0 6px rgba(232, 168, 73, 0.6)",
              }}
            >
              {hoursStr}
              <span className="desk-clock-colon">:</span>
              {minutesStr}
            </span>
          </div>
          <span
            className="absolute -bottom-[3px] left-[6px] w-[6px] h-[2px] bg-[#140e0c]"
            aria-hidden="true"
          />
          <span
            className="absolute -bottom-[3px] right-[6px] w-[6px] h-[2px] bg-[#140e0c]"
            aria-hidden="true"
          />
        </div>
      </div>

      <button
        type="button"
        onClick={onToggleLamp}
        title={lampOn ? "Turn desk lamp off" : "Turn desk lamp on"}
        aria-label={lampOn ? "Turn desk lamp off" : "Turn desk lamp on"}
        aria-pressed={lampOn}
        className="absolute right-[2px] bottom-[16px] z-[3] pixelated cursor-pointer rounded-[4px] focus-visible:outline-2 focus-visible:outline-accent"
        style={{ width: `${CUSHION_SIZE_PX}px`, height: `${CUSHION_SIZE_PX}px` }}
      >
        <span
          className="block w-full h-full pixelated"
          style={{
            backgroundImage: `url(/assets/props/${lampOn ? "desk_lamp_on.png" : "desk_lamp_off.png"})`,
            backgroundSize: `${CUSHION_SIZE_PX}px ${CUSHION_SIZE_PX}px`,
            backgroundRepeat: "no-repeat",
          }}
        />
      </button>
    </div>
  );
}
