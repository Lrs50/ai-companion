import type { CompanionManifest, CompanionStateName } from "../companion/types";
import { VerticalLivingWindow } from "../skyline/VerticalLivingWindow";
import { CatWindowDesk } from "./CatWindowDesk";

export interface ChatStudioRailProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  minutesOfDay: number;
  manifest: CompanionManifest | null;
  companionState: CompanionStateName;
  lampOn: boolean;
  onToggleLamp: () => void;
}

export function ChatStudioRail({
  collapsed,
  onToggleCollapse,
  minutesOfDay,
  manifest,
  companionState,
  lampOn,
  onToggleLamp,
}: ChatStudioRailProps) {
  if (collapsed) {
    return null;
  }

  const companionName = manifest?.name ?? "Nebi";

  return (
    <aside
      aria-label={`${companionName}'s window and desk`}
      className="hidden lg:flex w-[312px] shrink-0 bg-[#1c1716] border-l border-border-default flex-col h-full min-h-0"
    >
      <div className="flex-1 min-h-0 p-3 pb-1.5 flex flex-col">
        <VerticalLivingWindow
          minutesOfDay={minutesOfDay}
          onCollapse={onToggleCollapse}
          className="flex-1 min-h-[260px]"
        />
      </div>

      <CatWindowDesk
        manifest={manifest}
        companionState={companionState}
        minutesOfDay={minutesOfDay}
        lampOn={lampOn}
        onToggleLamp={onToggleLamp}
      />
    </aside>
  );
}
