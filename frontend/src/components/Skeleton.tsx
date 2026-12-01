type SkeletonProps = { className?: string };

/** Neutral placeholder block; compose several to match the shape of the content. */
export function Skeleton({ className = "" }: SkeletonProps) {
  return <div aria-hidden className={`animate-shimmer rounded-sm bg-subtle ${className}`} />;
}

/** Bar-chart shaped skeleton with deterministic heights. */
export function ChartSkeleton({ bars = 24 }: { bars?: number }) {
  return (
    <div aria-hidden className="flex h-full items-end gap-1.5 border-b border-border pb-px">
      {Array.from({ length: bars }, (_, i) => (
        <div
          key={i}
          className="flex-1 animate-shimmer rounded-t-sm bg-subtle"
          style={{ height: `${45 + ((i * 37) % 40)}%` }}
        />
      ))}
    </div>
  );
}
