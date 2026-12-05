export type CompanionStateName =
  | "idle"
  | "idle_stretch"
  | "idle_play"
  | "idle_groom"
  | "walking"
  | "jumping"
  | "landing"
  | "talking"
  | "alert"
  | "thinking"
  | "happy"
  | "sleeping"
  | "watching_city"
  | "grabbed";

export type PerchSpot = "skyline_ledge" | "cozy_corner" | "card_edge" | "page_bottom";

export interface SpriteStateDef {
  sprite: string;
  frames: number;
  fps: number;
  loop: boolean;
  frame_width?: number;
  frame_height?: number;
}

export interface IdleVariationChoice {
  state: CompanionStateName;
  weight: number;
}

export interface CompanionLocomotion {
  walk_speed_px: number;
  max_hop_x: number;
  max_hop_up: number;
  max_hop_down: number;
}

export interface CompanionManifest {
  id: string;
  name: string;
  frame_width: number;
  frame_height: number;
  baseline_y: number;
  grab_anchor?: {
    x: number;
    y: number;
  };
  locomotion?: CompanionLocomotion;
  idle_variations: {
    min_interval_seconds: number;
    max_interval_seconds: number;
    choices: IdleVariationChoice[];
  };
  states: Record<CompanionStateName, SpriteStateDef>;
  portraits: Record<string, string>;
}

export const COMPANION_DISPLAY_SCALE = 1.5;

export const DEFAULT_LOCOMOTION: CompanionLocomotion = {
  walk_speed_px: 76,
  max_hop_x: 360,
  max_hop_up: 320,
  max_hop_down: 420,
};

export const PERCH_LABELS: Record<PerchSpot, string> = {
  skyline_ledge: "Window sill",
  cozy_corner: "Cozy corner",
  card_edge: "Card edge",
  page_bottom: "Floor",
};

export function getStateFrameSize(
  manifest: CompanionManifest,
  state: CompanionStateName,
  scale = COMPANION_DISPLAY_SCALE,
): { widthPx: number; heightPx: number } {
  const def = manifest.states[state] ?? manifest.states.idle;
  const rawW = def.frame_width ?? manifest.frame_width;
  const rawH = def.frame_height ?? manifest.frame_height;
  return {
    widthPx: Math.round(rawW * scale),
    heightPx: Math.round(rawH * scale),
  };
}

export function pickWeightedIdleState(
  manifest: CompanionManifest,
  randomValue: number,
): CompanionStateName {
  const choices = manifest.idle_variations.choices;
  const totalWeight = choices.reduce((acc, item) => acc + item.weight, 0);
  if (totalWeight <= 0 || choices.length === 0) {
    return "idle_stretch";
  }
  let threshold = randomValue * totalWeight;
  for (const choice of choices) {
    threshold -= choice.weight;
    if (threshold <= 0) {
      return choice.state;
    }
  }
  return choices[choices.length - 1]?.state ?? "idle_stretch";
}
