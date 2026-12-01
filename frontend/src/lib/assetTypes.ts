/** The four ACCELQ asset types, in display order, with their categorical colours (tokens.css). */
import type { AssetType } from "../api/types";

export type AssetTypeKey = AssetType;

export const ASSET_TYPES: readonly { key: AssetTypeKey; label: string; color: string }[] = [
  { key: "test", label: "Tests", color: "var(--asset-test)" },
  { key: "reusable_action", label: "Reusable actions", color: "var(--asset-reusable)" },
  { key: "scenario", label: "Scenarios", color: "var(--asset-scenario)" },
  { key: "test_data", label: "Test data", color: "var(--asset-testdata)" },
];

export const ASSET_TYPE_LABEL: Record<AssetTypeKey, string> = Object.fromEntries(
  ASSET_TYPES.map((t) => [t.key, t.label.replace(/s$/, "")]),
) as Record<AssetTypeKey, string>;

export const ASSET_TYPE_COLOR: Record<AssetTypeKey, string> = Object.fromEntries(
  ASSET_TYPES.map((t) => [t.key, t.color]),
) as Record<AssetTypeKey, string>;
