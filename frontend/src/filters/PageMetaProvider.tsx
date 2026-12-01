import { useMemo, useState, type ReactNode } from "react";

import type { Meta } from "../api/types";
import { PageMetaContext } from "./pageMeta";

export function PageMetaProvider({ children }: { children: ReactNode }) {
  const [metas, setMetas] = useState<readonly Meta[]>([]);
  const value = useMemo(() => ({ metas, setMetas }), [metas]);
  return <PageMetaContext.Provider value={value}>{children}</PageMetaContext.Provider>;
}
