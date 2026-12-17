import type { ExtensionFrontendModule } from "@sdk";
import { FinanceHighlightsWidget } from "./FinanceHighlightsWidget";
import { FinanceOverviewWidget } from "./FinanceOverviewWidget";

const module: ExtensionFrontendModule = {
  widgets: {
    "finance.balance": FinanceOverviewWidget,
    "finance.highlights": FinanceHighlightsWidget,
  },
};

export default module;
