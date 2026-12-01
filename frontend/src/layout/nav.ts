import { BarChart3, Box, Clock, Play, Settings, TriangleAlert, User, type LucideIcon } from "lucide-react";

export type NavItem = { path: string; title: string; icon: LucideIcon };

export const MAIN_NAV: readonly NavItem[] = [
  { path: "/snapshot", title: "Snapshot", icon: BarChart3 },
  { path: "/users", title: "User Activity", icon: User },
  { path: "/executions", title: "Executions", icon: Play },
  { path: "/assets", title: "Asset Building", icon: Box },
  { path: "/flakiness", title: "Flakiness", icon: TriangleAlert },
  { path: "/regression", title: "Regression Time", icon: Clock },
];

export const SETTINGS_NAV: NavItem = { path: "/settings", title: "Settings", icon: Settings };

export const ALL_NAV: readonly NavItem[] = [...MAIN_NAV, SETTINGS_NAV];
