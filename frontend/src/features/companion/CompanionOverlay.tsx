import {
  type PointerEvent as ReactPointerEvent,
  type RefObject,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import type { ChatMessage } from "../../api/client";
import type { CompanionMood } from "../../api/preferences";
import type { StreamingState } from "../chat/useCompanionChat";
import type { SkyPhase } from "../skyline/celestial";
import { CompanionSprite } from "./CompanionSprite";
import { CozyCornerBed } from "./CozyCornerBed";
import { type AnchorSurface, type MovementStep, planNavigationSteps } from "./navigation";
import { SpeechBox } from "./SpeechBox";
import {
  COMPANION_DISPLAY_SCALE,
  type CompanionManifest,
  type CompanionStateName,
  DEFAULT_LOCOMOTION,
  getStateFrameSize,
  PERCH_LABELS,
  type PerchSpot,
  pickWeightedIdleState,
} from "./types";

interface CompanionOverlayProps {
  sillRef: RefObject<HTMLDivElement | null>;
  skylineCompact: boolean;
  cardsKey: string;
  skyPhase: SkyPhase;
  lampOn: boolean;
  displayName: string;
  messages: ChatMessage[];
  sendingChat: boolean;
  onSendChat: (content: string) => Promise<void>;
  requestedPerch: { spot: "skyline_ledge" | "cozy_corner"; seq: number } | null;
  onStatusChange?: (status: {
    companionName: string;
    perchLabel: string;
    state: CompanionStateName;
  }) => void;
  manifest?: CompanionManifest | null;
  streaming?: StreamingState;
  quickChatThreadId?: string | null;
  busyActionIds?: Record<string, boolean>;
  suggestFullChat?: boolean;
  onDismissSuggestFullChat?: () => void;
  onOpenFullChat?: () => void;
  onStopStreaming?: () => Promise<void>;
  onConfirmAction?: (actionId: string) => Promise<void>;
  onCancelAction?: (actionId: string) => Promise<void>;
  onUndoAction?: (actionId: string) => Promise<void>;
  liveMood?: CompanionMood | null;
  chatOpen?: boolean;
  onToggleChat?: () => void;
  onCloseChat?: () => void;
  onDockToDrawer?: () => void;
  onNewConversation?: () => Promise<void>;
  rightInsetPx?: number;
}

interface Point {
  x: number;
  y: number;
}

const DRAG_THRESHOLD_PX = 6;
const GRAVITY_PX_PER_SEC2 = 2400;
const MAX_FALL_SPEED = 1150;

export function CompanionOverlay({
  sillRef,
  skylineCompact,
  cardsKey,
  skyPhase,
  lampOn,
  displayName,
  messages,
  sendingChat,
  onSendChat,
  requestedPerch,
  onStatusChange,
  manifest: providedManifest,
  streaming,
  quickChatThreadId,
  busyActionIds,
  suggestFullChat,
  onDismissSuggestFullChat,
  onOpenFullChat,
  onStopStreaming,
  onConfirmAction,
  onCancelAction,
  onUndoAction,
  liveMood,
  chatOpen: controlledChatOpen,
  onToggleChat,
  onCloseChat,
  onDockToDrawer,
  onNewConversation,
  rightInsetPx = 0,
}: CompanionOverlayProps) {
  const [fetchedManifest, setFetchedManifest] = useState<CompanionManifest | null>(null);
  const manifest = providedManifest ?? fetchedManifest;
  const [perch, setPerch] = useState<PerchSpot>("skyline_ledge");
  const [perchedCardId, setPerchedCardId] = useState<string | null>(null);
  const [state, setState] = useState<CompanionStateName>("idle");
  const [forcedFrame, setForcedFrame] = useState<number | null>(null);
  const [pos, setPos] = useState<Point>({ x: 140, y: 77 });
  const [flipX, setFlipX] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [dragTiltDeg, setDragTiltDeg] = useState(0);
  const [internalChatOpen, setInternalChatOpen] = useState(false);
  const chatOpen = controlledChatOpen ?? internalChatOpen;

  const closeChat = useCallback(() => {
    if (onCloseChat) {
      onCloseChat();
    } else {
      setInternalChatOpen(false);
    }
  }, [onCloseChat]);

  const toggleChat = useCallback(() => {
    if (onToggleChat) {
      onToggleChat();
    } else {
      setInternalChatOpen((prev) => !prev);
    }
  }, [onToggleChat]);

  const cushionRef = useRef<HTMLDivElement | null>(null);
  const perchRef = useRef<PerchSpot>(perch);
  const perchedCardIdRef = useRef<string | null>(perchedCardId);
  const posRef = useRef<Point>(pos);
  const busyRef = useRef(false);
  const rafRef = useRef<number | null>(null);
  const timersRef = useRef<number[]>([]);
  const tiltTimerRef = useRef<number | null>(null);
  const moodTimerRef = useRef<number | null>(null);
  const draggingRef = useRef(dragging);
  const isStreamingActive = Boolean(streaming?.active) || sendingChat;
  const hasStreamingTokens = Boolean(streaming?.active && streaming.partialText.length > 0);
  const hasStreamingMode = streaming !== undefined;
  const streamingError = streaming?.error ?? null;
  const isStreamingActiveRef = useRef(isStreamingActive);
  const wasStreamingRef = useRef(false);
  const hadStreamingTokensRef = useRef(false);
  const dragRef = useRef<{
    pointerId: number;
    startClientX: number;
    startClientY: number;
    lastClientX: number;
    moved: boolean;
  } | null>(null);

  perchRef.current = perch;
  perchedCardIdRef.current = perchedCardId;
  posRef.current = pos;
  draggingRef.current = dragging;
  isStreamingActiveRef.current = isStreamingActive;

  const baseWidthPx = manifest ? Math.round(manifest.frame_width * COMPANION_DISPLAY_SCALE) : 96;
  const baselineY = manifest ? Math.round(manifest.baseline_y * COMPANION_DISPLAY_SCALE) : 90;
  const activeSize = manifest
    ? getStateFrameSize(manifest, state, COMPANION_DISPLAY_SCALE)
    : { widthPx: 96, heightPx: 96 };
  const grabbedSize = manifest
    ? getStateFrameSize(manifest, "grabbed", COMPANION_DISPLAY_SCALE)
    : { widthPx: 96, heightPx: 132 };
  const grabAnchorX = manifest?.grab_anchor?.x ?? 0.5;
  const grabAnchorY = manifest?.grab_anchor?.y ?? 0.05;
  const locomotion = manifest?.locomotion ?? DEFAULT_LOCOMOTION;

  const clearMoodTimer = useCallback(() => {
    if (moodTimerRef.current !== null) {
      window.clearTimeout(moodTimerRef.current);
      moodTimerRef.current = null;
    }
  }, []);

  const cancelMotion = useCallback(() => {
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    for (const id of timersRef.current) {
      window.clearTimeout(id);
    }
    timersRef.current = [];
    clearMoodTimer();
  }, [clearMoodTimer]);

  const schedule = useCallback((fn: () => void, ms: number) => {
    const id = window.setTimeout(fn, ms);
    timersRef.current.push(id);
    return id;
  }, []);

  useEffect(() => {
    return () => {
      cancelMotion();
    };
  }, [cancelMotion]);

  useEffect(() => {
    if (providedManifest) {
      return;
    }
    let active = true;
    fetch("/api/companions/nebi")
      .then((res) => res.json())
      .then((data: CompanionManifest) => {
        if (active) {
          setFetchedManifest(data);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [providedManifest]);

  const collectAnchors = useCallback((): AnchorSurface[] => {
    const anchors: AnchorSurface[] = [];
    const halfSprite = baseWidthPx / 2;

    const sill = sillRef.current?.getBoundingClientRect();
    if (sill && sill.width > baseWidthPx) {
      anchors.push({
        id: "skyline_ledge",
        spot: "skyline_ledge",
        surfaceY: Math.round(sill.top + 6),
        minX: Math.round(sill.left + 28 + halfSprite),
        maxX: Math.round(sill.right - 28 - halfSprite),
      });
    }

    const cards = Array.from(document.querySelectorAll<HTMLElement>("[data-card-id]"));
    for (const card of cards) {
      const rect = card.getBoundingClientRect();
      const cardId = card.dataset.cardId;
      if (cardId && rect.width >= baseWidthPx && rect.top >= 80 && rect.top <= window.innerHeight - 40) {
        anchors.push({
          id: `card:${cardId}`,
          spot: "card_edge",
          cardId,
          surfaceY: Math.round(rect.top + 3),
          minX: Math.round(rect.left + halfSprite + 4),
          maxX: Math.round(rect.right - halfSprite - 4),
        });
      }
    }

    const cushion = cushionRef.current?.getBoundingClientRect();
    if (cushion && cushion.width > 0) {
      const cushionCenter = Math.round(cushion.left + cushion.width / 2);
      anchors.push({
        id: "cozy_corner",
        spot: "cozy_corner",
        surfaceY: Math.round(cushion.top + Math.round(cushion.height * 0.56)),
        minX: cushionCenter - 20,
        maxX: cushionCenter + 20,
      });
    }

    anchors.push({
      id: "page_bottom",
      spot: "page_bottom",
      surfaceY: window.innerHeight - 2,
      minX: Math.round(halfSprite + 8),
      maxX: Math.max(
        Math.round(halfSprite + 16),
        Math.round(window.innerWidth - rightInsetPx - halfSprite - 8),
      ),
    });

    return anchors;
  }, [sillRef, baseWidthPx, rightInsetPx]);

  const findDropTarget = useCallback(
    (dropX: number, dropY: number): { x: number; y: number; anchor: AnchorSurface } => {
      const anchors = collectAnchors();
      const halfSprite = baseWidthPx / 2;
      const centerX = dropX + halfSprite;
      const pawY = dropY + baselineY;

      const covering = anchors.filter((a) => centerX >= a.minX - 24 && centerX <= a.maxX + 24);
      const belowOrOn = covering
        .filter((a) => {
          const downwardTolerance = a.spot === "card_edge" ? 28 : a.spot === "cozy_corner" ? 24 : 6;
          return a.surfaceY >= pawY - downwardTolerance;
        })
        .sort((a, b) => a.surfaceY - b.surfaceY);

      const chosen = belowOrOn[0] ?? anchors[anchors.length - 1]!;
      const clampedCenter = Math.max(chosen.minX, Math.min(centerX, chosen.maxX));
      const finalX = Math.max(
        4,
        Math.min(Math.round(clampedCenter - halfSprite), window.innerWidth - baseWidthPx - 4),
      );
      const finalY = Math.round(chosen.surfaceY - baselineY);
      return { x: finalX, y: finalY, anchor: chosen };
    },
    [collectAnchors, baseWidthPx, baselineY],
  );

  const settleOnAnchor = useCallback(
    (anchor: AnchorSurface) => {
      setPerch(anchor.spot);
      setPerchedCardId(anchor.cardId ?? null);
      setForcedFrame(null);
      setState("landing");
      schedule(() => {
        setState(skyPhase === "night" && anchor.spot === "cozy_corner" ? "sleeping" : "idle");
        busyRef.current = false;
      }, 380);
    },
    [schedule, skyPhase],
  );

  const gravityDropTo = useCallback(
    (startX: number, startY: number, target: { x: number; y: number; anchor: AnchorSurface }) => {
      cancelMotion();
      busyRef.current = true;
      const distanceY = target.y - startY;

      if (distanceY <= 6) {
        setPos({ x: target.x, y: target.y });
        settleOnAnchor(target.anchor);
        return;
      }

      setState("landing");
      setForcedFrame(0);
      let currentY = startY;
      let velocity = 90;
      let lastTime = performance.now();

      const tick = (now: number) => {
        const dt = Math.min(0.05, (now - lastTime) / 1000);
        lastTime = now;
        velocity = Math.min(MAX_FALL_SPEED, velocity + GRAVITY_PX_PER_SEC2 * dt);
        currentY += velocity * dt;

        if (currentY >= target.y) {
          rafRef.current = null;
          setPos({ x: target.x, y: target.y });
          settleOnAnchor(target.anchor);
          return;
        }
        const progress = Math.min(1, (currentY - startY) / distanceY);
        const currentX = Math.round(startX + (target.x - startX) * progress);
        setPos({ x: currentX, y: Math.round(currentY) });
        rafRef.current = window.requestAnimationFrame(tick);
      };

      rafRef.current = window.requestAnimationFrame(tick);
    },
    [cancelMotion, settleOnAnchor],
  );

  const resolveCurrentAnchor = useCallback(
    (anchors: AnchorSurface[]): AnchorSurface => {
      const currentSpot = perchRef.current;
      if (currentSpot === "card_edge" && perchedCardIdRef.current) {
        const card = anchors.find((a) => a.cardId === perchedCardIdRef.current);
        if (card) {
          return card;
        }
      }
      return anchors.find((a) => a.spot === currentSpot) ?? anchors[anchors.length - 1]!;
    },
    [],
  );

  useEffect(() => {
    if (!manifest) {
      return;
    }
    const syncPosition = () => {
      if (busyRef.current || dragRef.current?.moved) {
        return;
      }
      const anchors = collectAnchors();
      const halfSprite = baseWidthPx / 2;
      const currentSpot = perchRef.current;

      if (currentSpot === "card_edge") {
        const cardAnchor = anchors.find(
          (a) => a.spot === "card_edge" && a.cardId === perchedCardIdRef.current,
        );
        if (!cardAnchor) {
          const drop = findDropTarget(posRef.current.x, posRef.current.y);
          gravityDropTo(posRef.current.x, posRef.current.y, drop);
          return;
        }
        const centerX = Math.max(
          cardAnchor.minX,
          Math.min(posRef.current.x + halfSprite, cardAnchor.maxX),
        );
        setPos({
          x: Math.round(centerX - halfSprite),
          y: Math.round(cardAnchor.surfaceY - baselineY),
        });
        return;
      }

      const anchor = anchors.find((a) => a.spot === currentSpot);
      if (!anchor) {
        return;
      }
      const desiredCenter =
        currentSpot === "cozy_corner"
          ? Math.round((anchor.minX + anchor.maxX) / 2)
          : Math.max(anchor.minX, Math.min(posRef.current.x + halfSprite, anchor.maxX));
      setPos({
        x: Math.round(desiredCenter - halfSprite),
        y: Math.round(anchor.surfaceY - baselineY),
      });
    };

    syncPosition();
    window.addEventListener("resize", syncPosition);
    return () => window.removeEventListener("resize", syncPosition);
  }, [
    manifest,
    skylineCompact,
    cardsKey,
    collectAnchors,
    findDropTarget,
    gravityDropTo,
    baseWidthPx,
    baselineY,
  ]);

  useEffect(() => {
    onStatusChange?.({
      companionName: manifest?.name ?? "Nebi",
      perchLabel: PERCH_LABELS[perch],
      state,
    });
  }, [manifest?.name, perch, state, onStatusChange]);

  const executeMovementSteps = useCallback(
    (steps: MovementStep[]) => {
      if (steps.length === 0) {
        return;
      }
      cancelMotion();
      busyRef.current = true;
      const halfSprite = baseWidthPx / 2;

      const runStep = (index: number) => {
        const step = steps[index];
        if (!step) {
          const lastAnchor = steps[steps.length - 1]?.anchor;
          setForcedFrame(null);
          if (lastAnchor?.spot === "cozy_corner" && skyPhase === "night") {
            setState("sleeping");
          } else if (lastAnchor?.spot === "skyline_ledge" && Math.random() < 0.35) {
            setState("watching_city");
          } else {
            setState("idle");
          }
          busyRef.current = false;
          return;
        }

        const targetX = Math.round(step.toCenterX - halfSprite);
        const targetY = Math.round(step.anchor.surfaceY - baselineY);
        const start = { ...posRef.current };

        if (step.kind === "walk") {
          const dist = Math.abs(targetX - start.x);
          if (dist < 10) {
            setPos({ x: targetX, y: targetY });
            runStep(index + 1);
            return;
          }
          setFlipX(targetX < start.x);
          setForcedFrame(null);
          setState("walking");

          const durationMs = Math.max(
            400,
            Math.round((dist / locomotion.walk_speed_px) * 1000),
          );
          const startTime = performance.now();

          const walkTick = (now: number) => {
            const t = Math.min(1, (now - startTime) / durationMs);
            setPos({ x: Math.round(start.x + (targetX - start.x) * t), y: targetY });
            if (t >= 1) {
              rafRef.current = null;
              setPerch(step.anchor.spot);
              setPerchedCardId(step.anchor.cardId ?? null);
              runStep(index + 1);
              return;
            }
            rafRef.current = window.requestAnimationFrame(walkTick);
          };

          rafRef.current = window.requestAnimationFrame(walkTick);
          return;
        }

        setFlipX(targetX < start.x);
        setState("jumping");
        setForcedFrame(0);

        schedule(() => {
          const dist = Math.hypot(targetX - start.x, targetY - start.y);
          const durationMs = Math.max(360, Math.min(580, Math.round(280 + dist * 0.42)));
          const arcHeight = Math.max(44, Math.min(96, Math.round(44 + dist * 0.12)));
          const ctrlX = (start.x + targetX) / 2;
          const ctrlY = Math.min(start.y, targetY) - arcHeight;
          const startTime = performance.now();

          const hopTick = (now: number) => {
            const t = Math.min(1, (now - startTime) / durationMs);
            const oneMinus = 1 - t;
            const x = oneMinus * oneMinus * start.x + 2 * oneMinus * t * ctrlX + t * t * targetX;
            const y = oneMinus * oneMinus * start.y + 2 * oneMinus * t * ctrlY + t * t * targetY;
            setPos({ x: Math.round(x), y: Math.round(y) });

            if (t < 0.25) {
              setState("jumping");
              setForcedFrame(1);
            } else if (t < 0.55) {
              setState("jumping");
              setForcedFrame(2);
            } else if (t < 0.74) {
              setState("jumping");
              setForcedFrame(3);
            } else {
              setState("landing");
              setForcedFrame(0);
            }

            if (t >= 1) {
              rafRef.current = null;
              setPerch(step.anchor.spot);
              setPerchedCardId(step.anchor.cardId ?? null);
              setForcedFrame(null);
              setState("landing");
              schedule(() => runStep(index + 1), 320);
              return;
            }
            rafRef.current = window.requestAnimationFrame(hopTick);
          };

          rafRef.current = window.requestAnimationFrame(hopTick);
        }, 125);
      };

      runStep(0);
    },
    [cancelMotion, baseWidthPx, baselineY, locomotion.walk_speed_px, schedule, skyPhase],
  );

  const navigateToSpot = useCallback(
    (targetSpot: PerchSpot, desiredCenterX?: number) => {
      const anchors = collectAnchors();
      const startAnchor = resolveCurrentAnchor(anchors);
      const candidates = anchors.filter((a) => a.spot === targetSpot);
      const goalAnchor = candidates[Math.floor(Math.random() * candidates.length)];
      if (!goalAnchor) {
        return;
      }

      const defaultGoalX =
        targetSpot === "cozy_corner"
          ? Math.round((goalAnchor.minX + goalAnchor.maxX) / 2)
          : targetSpot === "card_edge"
            ? Math.round(goalAnchor.maxX - 18)
            : Math.round(
                goalAnchor.minX + Math.min(140, (goalAnchor.maxX - goalAnchor.minX) * 0.25),
              );

      const steps = planNavigationSteps({
        anchors,
        startAnchor,
        startCenterX: posRef.current.x + baseWidthPx / 2,
        goalAnchor,
        goalCenterX: desiredCenterX ?? defaultGoalX,
        locomotion,
      });
      executeMovementSteps(steps);
    },
    [collectAnchors, resolveCurrentAnchor, baseWidthPx, locomotion, executeMovementSteps],
  );

  useEffect(() => {
    if (!requestedPerch || !manifest) {
      return;
    }
    navigateToSpot(requestedPerch.spot);
  }, [requestedPerch, manifest, navigateToSpot]);

  useEffect(() => {
    if (!manifest || chatOpen || dragging) {
      return;
    }
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      return;
    }

    let cancelled = false;
    let nextTimer = 0;

    const scheduleNextBehavior = () => {
      if (cancelled) {
        return;
      }
      const baseDelay = skyPhase === "night" ? 28000 : 18000;
      const delay = baseDelay + Math.random() * 24000;
      nextTimer = window.setTimeout(() => {
        if (cancelled) {
          return;
        }
        if (!busyRef.current && !chatOpen && !dragRef.current && !isStreamingActiveRef.current) {
          const roll = Math.random();
          if (roll < 0.45) {
            setForcedFrame(null);
            setState(pickWeightedIdleState(manifest, Math.random()));
          } else if (
            roll < 0.74 &&
            (perchRef.current === "skyline_ledge" || perchRef.current === "page_bottom")
          ) {
            const minX = 96;
            const maxX = Math.max(minX + 60, window.innerWidth - 96);
            const nextCenterX = minX + Math.random() * (maxX - minX);
            navigateToSpot(perchRef.current, nextCenterX);
          } else if (roll < 0.9) {
            const spots: PerchSpot[] = ["skyline_ledge", "cozy_corner", "card_edge"];
            const others = spots.filter((spot) => spot !== perchRef.current);
            const chosen = others[Math.floor(Math.random() * others.length)] ?? "skyline_ledge";
            navigateToSpot(chosen);
          } else {
            setForcedFrame(null);
            setState(skyPhase === "night" ? "sleeping" : "watching_city");
          }
        }
        scheduleNextBehavior();
      }, delay);
    };

    scheduleNextBehavior();
    return () => {
      cancelled = true;
      window.clearTimeout(nextTimer);
    };
  }, [manifest, chatOpen, dragging, navigateToSpot, skyPhase]);

  useEffect(() => {
    if (busyRef.current || dragging) {
      wasStreamingRef.current = isStreamingActive;
      if (hasStreamingTokens) {
        hadStreamingTokensRef.current = true;
      }
      return;
    }

    if (hasStreamingTokens) {
      clearMoodTimer();
      wasStreamingRef.current = true;
      hadStreamingTokensRef.current = true;
      setForcedFrame(null);
      setState("talking");
      return;
    }

    if (isStreamingActive) {
      clearMoodTimer();
      wasStreamingRef.current = true;
      setForcedFrame(null);
      setState("thinking");
      return;
    }

    if (hasStreamingMode && wasStreamingRef.current) {
      const hadTokens = hadStreamingTokensRef.current;
      wasStreamingRef.current = false;
      hadStreamingTokensRef.current = false;
      clearMoodTimer();
      setForcedFrame(null);
      if (streamingError) {
        setState("alert");
        moodTimerRef.current = window.setTimeout(() => {
          moodTimerRef.current = null;
          if (!busyRef.current && !draggingRef.current && !isStreamingActiveRef.current) {
            setState("idle");
          }
        }, 1500);
      } else if (hadTokens) {
        setState("happy");
        moodTimerRef.current = window.setTimeout(() => {
          moodTimerRef.current = null;
          if (!busyRef.current && !draggingRef.current && !isStreamingActiveRef.current) {
            setState("idle");
          }
        }, 1500);
      } else {
        setState("idle");
      }
    } else {
      wasStreamingRef.current = false;
      hadStreamingTokensRef.current = false;
    }
  }, [
    isStreamingActive,
    hasStreamingTokens,
    hasStreamingMode,
    streamingError,
    dragging,
    clearMoodTimer,
  ]);

  useEffect(() => {
    if (!liveMood || busyRef.current || draggingRef.current || isStreamingActiveRef.current) {
      return;
    }
    clearMoodTimer();
    setForcedFrame(null);
    setState(liveMood);
    if (liveMood !== "idle") {
      moodTimerRef.current = window.setTimeout(() => {
        moodTimerRef.current = null;
        if (!busyRef.current && !draggingRef.current && !isStreamingActiveRef.current) {
          setState("idle");
        }
      }, 3500);
    }
  }, [liveMood, clearMoodTimer]);

  const handleNonLoopComplete = useCallback(() => {
    if (busyRef.current) {
      return;
    }
    setState("idle");
  }, []);

  function handlePointerDown(event: ReactPointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) {
      return;
    }
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      pointerId: event.pointerId,
      startClientX: event.clientX,
      startClientY: event.clientY,
      lastClientX: event.clientX,
      moved: false,
    };
  }

  function handlePointerMove(event: ReactPointerEvent<HTMLButtonElement>) {
    const active = dragRef.current;
    if (!active || active.pointerId !== event.pointerId) {
      return;
    }
    const dx = event.clientX - active.startClientX;
    const dy = event.clientY - active.startClientY;
    if (!active.moved && Math.hypot(dx, dy) < DRAG_THRESHOLD_PX) {
      return;
    }
    if (!active.moved) {
      active.moved = true;
      cancelMotion();
      busyRef.current = true;
      setDragging(true);
      closeChat();
      setFlipX(false);
      setForcedFrame(null);
      setState("grabbed");
    }

    const vx = event.clientX - active.lastClientX;
    active.lastClientX = event.clientX;
    const targetTilt = Math.max(-12, Math.min(12, -vx * 0.85));
    setDragTiltDeg(targetTilt);
    if (tiltTimerRef.current !== null) {
      window.clearTimeout(tiltTimerRef.current);
    }
    tiltTimerRef.current = window.setTimeout(() => setDragTiltDeg(0), 110);

    const anchorOffsetX = Math.round(grabbedSize.widthPx * grabAnchorX);
    const anchorOffsetY = Math.round(grabbedSize.heightPx * grabAnchorY);
    const nextX = Math.max(
      0,
      Math.min(Math.round(event.clientX - anchorOffsetX), window.innerWidth - grabbedSize.widthPx),
    );
    const nextY = Math.max(
      0,
      Math.min(
        Math.round(event.clientY - anchorOffsetY),
        window.innerHeight - grabbedSize.heightPx + 8,
      ),
    );
    setPos({ x: nextX, y: nextY });
  }

  function finishPointerInteraction(event: ReactPointerEvent<HTMLButtonElement>) {
    const active = dragRef.current;
    if (!active || active.pointerId !== event.pointerId) {
      return;
    }
    dragRef.current = null;
    if (tiltTimerRef.current !== null) {
      window.clearTimeout(tiltTimerRef.current);
      tiltTimerRef.current = null;
    }
    setDragTiltDeg(0);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }

    if (!active.moved) {
      const opening = !chatOpen;
      toggleChat();
      if (opening && !busyRef.current) {
        setForcedFrame(null);
        setState("happy");
        schedule(() => setState("idle"), 1100);
      }
      return;
    }

    setDragging(false);
    const releaseY = posRef.current.y + Math.round((grabbedSize.heightPx - baseWidthPx) * 0.5);
    const drop = findDropTarget(posRef.current.x, releaseY);
    gravityDropTo(posRef.current.x, releaseY, drop);
  }

  async function handleSendFromBox(content: string) {
    clearMoodTimer();
    setForcedFrame(null);
    setState("thinking");
    try {
      await onSendChat(content);
      if (!hasStreamingMode) {
        setState("talking");
        schedule(() => {
          setState("happy");
          schedule(() => setState("idle"), 1500);
        }, 1400);
      }
    } catch {
      setState("alert");
      schedule(() => setState("idle"), 1500);
    }
  }

  return (
    <>
      <CozyCornerBed
        lampOn={lampOn}
        cushionRef={cushionRef}
        className="fixed bottom-1 pointer-events-none transition-[right] duration-[180ms]"
        style={{
          right: `${rightInsetPx + 12}px`,
          zIndex: "var(--z-grid)",
        }}
      />

      {manifest && (
        <div
          className="fixed inset-0 pointer-events-none"
          style={{ zIndex: "var(--z-companion)" }}
        >
          <button
            type="button"
            data-companion-trigger="true"
            aria-label={`${manifest.name} companion`}
            title={`Click to chat with ${manifest.name}, drag to move`}
            onPointerDown={handlePointerDown}
            onPointerMove={handlePointerMove}
            onPointerUp={finishPointerInteraction}
            onPointerCancel={finishPointerInteraction}
            onKeyDown={(e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                toggleChat();
              }
            }}
            className={`pointer-events-auto fixed p-0 border-0 bg-transparent touch-none focus-visible:outline-2 focus-visible:outline-border-focus rounded-[4px] hover:drop-shadow-[0_0_4px_rgba(232,168,73,0.45)] ${
              dragging ? "cursor-grabbing" : "cursor-grab"
            }`}
            style={{
              left: `${pos.x}px`,
              top: `${pos.y}px`,
              width: `${activeSize.widthPx}px`,
              height: `${activeSize.heightPx}px`,
              transform: dragTiltDeg !== 0 ? `rotate(${dragTiltDeg}deg)` : undefined,
              transformOrigin: `${Math.round(grabAnchorX * 100)}% ${Math.round(grabAnchorY * 100)}%`,
              transition: dragging ? "transform 110ms ease-out" : undefined,
            }}
          >
            <CompanionSprite
              manifest={manifest}
              state={state}
              flipX={flipX}
              scale={COMPANION_DISPLAY_SCALE}
              forcedFrame={forcedFrame}
              onComplete={handleNonLoopComplete}
            />
          </button>
        </div>
      )}

      {manifest && (
        <SpeechBox
          open={chatOpen}
          anchorX={pos.x}
          anchorY={pos.y}
          spriteSize={baseWidthPx}
          companionName={manifest.name}
          displayName={displayName}
          messages={messages}
          sending={sendingChat}
          onSend={handleSendFromBox}
          onClose={closeChat}
          onDockToDrawer={onDockToDrawer}
          onNewConversation={onNewConversation}
          streaming={streaming}
          quickChatThreadId={quickChatThreadId}
          busyActionIds={busyActionIds}
          suggestFullChat={suggestFullChat}
          onDismissSuggestFullChat={onDismissSuggestFullChat}
          onOpenFullChat={onOpenFullChat}
          onStopStreaming={onStopStreaming}
          onConfirmAction={onConfirmAction}
          onCancelAction={onCancelAction}
          onUndoAction={onUndoAction}
        />
      )}
    </>
  );
}
