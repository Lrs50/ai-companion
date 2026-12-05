import type { CompanionLocomotion, PerchSpot } from "./types";

export interface AnchorSurface {
  id: string;
  spot: PerchSpot;
  cardId?: string;
  surfaceY: number;
  minX: number;
  maxX: number;
}

export interface MovementStep {
  kind: "walk" | "hop";
  toCenterX: number;
  anchor: AnchorSurface;
}

function clamp(value: number, min: number, max: number): number {
  return Math.max(min, Math.min(value, max));
}

function closestPointsBetweenSpans(
  from: AnchorSurface,
  to: AnchorSurface,
): { fromX: number; toX: number; dx: number } {
  const overlapMin = Math.max(from.minX, to.minX);
  const overlapMax = Math.min(from.maxX, to.maxX);
  if (overlapMin <= overlapMax) {
    const mid = Math.round((overlapMin + overlapMax) / 2);
    return { fromX: mid, toX: mid, dx: 0 };
  }
  if (from.maxX < to.minX) {
    return { fromX: from.maxX, toX: to.minX, dx: to.minX - from.maxX };
  }
  return { fromX: from.minX, toX: to.maxX, dx: from.minX - to.maxX };
}

function edgeCost(
  from: AnchorSurface,
  to: AnchorSurface,
  locomotion: CompanionLocomotion,
): number | null {
  if (from.id === to.id) {
    return null;
  }
  const { dx } = closestPointsBetweenSpans(from, to);
  const dy = to.surfaceY - from.surfaceY;
  const goingUp = dy < 0;
  const absDy = Math.abs(dy);

  if (dx > locomotion.max_hop_x) {
    return null;
  }
  if (goingUp && absDy > locomotion.max_hop_up) {
    return null;
  }
  if (!goingUp && absDy > locomotion.max_hop_down) {
    return null;
  }
  return Math.hypot(dx, absDy) + 120;
}

function pickTakeoffAndLandingX(
  from: AnchorSurface,
  to: AnchorSurface,
  currentCenterX: number,
  goalCenterX: number,
): { takeoffX: number; landX: number } {
  const overlapMin = Math.max(from.minX, to.minX);
  const overlapMax = Math.min(from.maxX, to.maxX);
  if (overlapMin <= overlapMax) {
    const desired = clamp(goalCenterX, overlapMin, overlapMax);
    const takeoffX = clamp(
      Math.abs(currentCenterX - desired) < 90 ? currentCenterX : desired,
      overlapMin,
      overlapMax,
    );
    return { takeoffX: Math.round(takeoffX), landX: Math.round(desired) };
  }
  const { fromX, toX } = closestPointsBetweenSpans(from, to);
  return { takeoffX: Math.round(fromX), landX: Math.round(toX) };
}

export function planNavigationSteps(params: {
  anchors: AnchorSurface[];
  startAnchor: AnchorSurface;
  startCenterX: number;
  goalAnchor: AnchorSurface;
  goalCenterX: number;
  locomotion: CompanionLocomotion;
}): MovementStep[] {
  const { anchors, startAnchor, startCenterX, goalAnchor, goalCenterX, locomotion } = params;
  const clampedGoalX = Math.round(clamp(goalCenterX, goalAnchor.minX, goalAnchor.maxX));

  if (startAnchor.id === goalAnchor.id) {
    if (Math.abs(clampedGoalX - startCenterX) < 12) {
      return [];
    }
    return [{ kind: "walk", toCenterX: clampedGoalX, anchor: goalAnchor }];
  }

  const findPlatformChain = (relaxed: boolean): AnchorSurface[] | null => {
    const reach: CompanionLocomotion = relaxed
      ? {
          ...locomotion,
          max_hop_x: locomotion.max_hop_x * 2.4,
          max_hop_up: locomotion.max_hop_up * 2.8,
          max_hop_down: locomotion.max_hop_down * 2.8,
        }
      : locomotion;

    const dist = new Map<string, number>();
    const prev = new Map<string, string>();
    const unvisited = new Set<string>(anchors.map((a) => a.id));
    const byId = new Map<string, AnchorSurface>(anchors.map((a) => [a.id, a]));
    dist.set(startAnchor.id, 0);

    while (unvisited.size > 0) {
      let currentId: string | null = null;
      let best = Number.POSITIVE_INFINITY;
      for (const id of unvisited) {
        const d = dist.get(id) ?? Number.POSITIVE_INFINITY;
        if (d < best) {
          best = d;
          currentId = id;
        }
      }
      if (currentId === null || !Number.isFinite(best)) {
        break;
      }
      if (currentId === goalAnchor.id) {
        break;
      }
      unvisited.delete(currentId);
      const current = byId.get(currentId);
      if (!current) {
        continue;
      }

      for (const candidateId of unvisited) {
        const candidate = byId.get(candidateId);
        if (!candidate) {
          continue;
        }
        const cost = edgeCost(current, candidate, reach);
        if (cost === null) {
          continue;
        }
        const total = best + cost;
        if (total < (dist.get(candidateId) ?? Number.POSITIVE_INFINITY)) {
          dist.set(candidateId, total);
          prev.set(candidateId, currentId);
        }
      }
    }

    if (!dist.has(goalAnchor.id)) {
      return null;
    }

    const chain: AnchorSurface[] = [];
    let cursor: string | undefined = goalAnchor.id;
    while (cursor) {
      const node = byId.get(cursor);
      if (node) {
        chain.push(node);
      }
      if (cursor === startAnchor.id) {
        break;
      }
      cursor = prev.get(cursor);
    }
    chain.reverse();
    return chain[0]?.id === startAnchor.id ? chain : null;
  };

  const chain = findPlatformChain(false) ?? findPlatformChain(true) ?? [startAnchor, goalAnchor];
  const steps: MovementStep[] = [];
  let cursorX = startCenterX;

  for (let i = 0; i < chain.length - 1; i += 1) {
    const from = chain[i]!;
    const to = chain[i + 1]!;
    const isFinalHop = i === chain.length - 2;
    const { takeoffX, landX } = pickTakeoffAndLandingX(
      from,
      to,
      cursorX,
      isFinalHop ? clampedGoalX : (to.minX + to.maxX) / 2,
    );

    if (Math.abs(takeoffX - cursorX) >= 16) {
      steps.push({ kind: "walk", toCenterX: takeoffX, anchor: from });
      cursorX = takeoffX;
    }
    const landingCenter = isFinalHop ? clamp(landX, to.minX, to.maxX) : landX;
    steps.push({ kind: "hop", toCenterX: Math.round(landingCenter), anchor: to });
    cursorX = landingCenter;
  }

  if (Math.abs(clampedGoalX - cursorX) >= 16) {
    steps.push({ kind: "walk", toCenterX: clampedGoalX, anchor: goalAnchor });
  }

  return steps;
}
