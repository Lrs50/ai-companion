export type SkyPhase = "morning" | "day" | "golden_hour" | "dusk" | "night";

export interface SkyPhaseVisual {
  phase: SkyPhase;
  label: string;
  gradient: string;
  ambientWash: string;
  windowGlowOpacity: number;
  starOpacity: number;
  cloudOpacity: number;
  cloudFilter: string;
  lampOn: boolean;
}

export interface CelestialBody {
  kind: "sun" | "moon";
  xPercent: number;
  yPercent: number;
}

export const PHASE_PREVIEW_MINUTES: Record<SkyPhase, number> = {
  morning: 7 * 60 + 30,
  day: 13 * 60,
  golden_hour: 17 * 60 + 45,
  dusk: 19 * 60 + 30,
  night: 22 * 60 + 30,
};

export function normalizeMinutesOfDay(minutes: number): number {
  const mod = minutes % 1440;
  return mod < 0 ? mod + 1440 : mod;
}

export function getSkyPhase(minutesOfDay: number): SkyPhase {
  const m = normalizeMinutesOfDay(minutesOfDay);
  if (m >= 330 && m < 600) {
    return "morning";
  }
  if (m >= 600 && m < 990) {
    return "day";
  }
  if (m >= 990 && m < 1140) {
    return "golden_hour";
  }
  if (m >= 1140 && m < 1230) {
    return "dusk";
  }
  return "night";
}

export function getSkyPhaseVisual(phase: SkyPhase): SkyPhaseVisual {
  switch (phase) {
    case "morning":
      return {
        phase,
        label: "Morning",
        gradient: "linear-gradient(180deg, var(--sky-morning-top) 0%, var(--sky-morning-horizon) 100%)",
        ambientWash: "rgba(142, 184, 212, 0.04)",
        windowGlowOpacity: 0,
        starOpacity: 0,
        cloudOpacity: 0.78,
        cloudFilter: "brightness(1.06) sepia(0.08)",
        lampOn: false,
      };
    case "day":
      return {
        phase,
        label: "Day",
        gradient: "linear-gradient(180deg, var(--sky-day-top) 0%, var(--sky-day-horizon) 100%)",
        ambientWash: "rgba(106, 154, 196, 0.03)",
        windowGlowOpacity: 0,
        starOpacity: 0,
        cloudOpacity: 0.72,
        cloudFilter: "brightness(1.04)",
        lampOn: false,
      };
    case "golden_hour":
      return {
        phase,
        label: "Golden Hour",
        gradient:
          "linear-gradient(180deg, var(--sky-golden-top) 0%, var(--sky-golden-mid) 56%, var(--sky-golden-horizon) 100%)",
        ambientWash: "rgba(232, 168, 73, 0.05)",
        windowGlowOpacity: 0.35,
        starOpacity: 0.1,
        cloudOpacity: 0.85,
        cloudFilter: "sepia(0.35) saturate(1.25) brightness(0.96)",
        lampOn: false,
      };
    case "dusk":
      return {
        phase,
        label: "Dusk",
        gradient: "linear-gradient(180deg, var(--sky-dusk-top) 0%, var(--sky-dusk-horizon) 100%)",
        ambientWash: "rgba(105, 70, 94, 0.06)",
        windowGlowOpacity: 0.85,
        starOpacity: 0.55,
        cloudOpacity: 0.45,
        cloudFilter: "brightness(0.62) hue-rotate(-14deg) saturate(0.8)",
        lampOn: true,
      };
    case "night":
      return {
        phase,
        label: "Night",
        gradient: "linear-gradient(180deg, var(--sky-night-top) 0%, var(--sky-night-horizon) 100%)",
        ambientWash: "rgba(17, 21, 41, 0.08)",
        windowGlowOpacity: 1,
        starOpacity: 0.95,
        cloudOpacity: 0.28,
        cloudFilter: "brightness(0.42) saturate(0.65)",
        lampOn: true,
      };
  }
}

export function getCelestialBody(minutesOfDay: number): CelestialBody {
  const m = normalizeMinutesOfDay(minutesOfDay);
  const sunrise = 330;
  const sunset = 1170;

  if (m >= sunrise && m < sunset) {
    const progress = (m - sunrise) / (sunset - sunrise);
    const xPercent = 10 + progress * 80;
    const arc = 4 * progress * (1 - progress);
    const yPercent = 72 - arc * 54;
    return { kind: "sun", xPercent, yPercent };
  }

  const nightDuration = 1440 - (sunset - sunrise);
  const elapsed = m >= sunset ? m - sunset : m + (1440 - sunset);
  const progress = elapsed / nightDuration;
  const xPercent = 12 + progress * 76;
  const arc = 4 * progress * (1 - progress);
  const yPercent = 66 - arc * 48;
  return { kind: "moon", xPercent, yPercent };
}

export interface SkyStar {
  x: number;
  y: number;
  size: 2 | 4;
  delay: string;
}

export const HORIZONTAL_SKY_STARS: ReadonlyArray<SkyStar> = [
  { x: 6, y: 14, size: 2, delay: "0s" },
  { x: 13, y: 26, size: 2, delay: "1.1s" },
  { x: 19, y: 11, size: 4, delay: "2.3s" },
  { x: 27, y: 22, size: 2, delay: "0.7s" },
  { x: 34, y: 15, size: 2, delay: "3.1s" },
  { x: 43, y: 9, size: 4, delay: "1.8s" },
  { x: 51, y: 24, size: 2, delay: "0.4s" },
  { x: 58, y: 13, size: 2, delay: "2.7s" },
  { x: 66, y: 19, size: 4, delay: "1.4s" },
  { x: 74, y: 11, size: 2, delay: "3.5s" },
  { x: 82, y: 23, size: 2, delay: "0.9s" },
  { x: 89, y: 14, size: 4, delay: "2.1s" },
  { x: 94, y: 27, size: 2, delay: "1.6s" },
];

export const VERTICAL_SKY_STARS: ReadonlyArray<SkyStar> = [
  { x: 18, y: 9, size: 2, delay: "0s" },
  { x: 34, y: 15, size: 4, delay: "1.2s" },
  { x: 54, y: 8, size: 2, delay: "2.4s" },
  { x: 74, y: 13, size: 2, delay: "0.6s" },
  { x: 82, y: 20, size: 4, delay: "3.1s" },
  { x: 24, y: 24, size: 2, delay: "1.7s" },
  { x: 62, y: 22, size: 2, delay: "0.4s" },
  { x: 44, y: 31, size: 2, delay: "2.8s" },
  { x: 78, y: 33, size: 2, delay: "1.5s" },
  { x: 21, y: 38, size: 4, delay: "2.1s" },
  { x: 66, y: 40, size: 2, delay: "3.4s" },
  { x: 48, y: 49, size: 2, delay: "0.9s" },
];

export function formatMinutesHHMM(minutesOfDay: number): string {
  const m = Math.floor(normalizeMinutesOfDay(minutesOfDay));
  const hours = Math.floor(m / 60);
  const mins = m % 60;
  return `${String(hours).padStart(2, "0")}:${String(mins).padStart(2, "0")}`;
}
