/** Optional button in an empty state ("Clear filters"). */
export type EmptyAction = { label: string; onClick: () => void };

/** Every data card is in exactly one of these states. */
export type CardState =
  | { status: "loading" }
  | { status: "error"; onRetry: () => void; message?: string }
  | { status: "empty"; reason: string; action?: EmptyAction }
  | { status: "ready" };

type QueryLike = { isPending: boolean; isError: boolean; error: Error | null; refetch: () => unknown };

/** Map a TanStack query (plus an emptiness reason for its data, or false) to a CardState. */
export function cardState(query: QueryLike, empty: string | false, action?: EmptyAction): CardState {
  if (query.isPending) return { status: "loading" };
  if (query.isError) {
    const retry = () => void query.refetch();
    return query.error ? { status: "error", onRetry: retry, message: query.error.message } : { status: "error", onRetry: retry };
  }
  if (!empty) return { status: "ready" };
  return action ? { status: "empty", reason: empty, action } : { status: "empty", reason: empty };
}
