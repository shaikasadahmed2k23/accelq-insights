type ToggleProps = { label: string; checked: boolean; onChange: (checked: boolean) => void; dimmed?: boolean };

export function Toggle({ label, checked, onChange, dimmed = false }: ToggleProps) {
  const on = dimmed ? "bg-neutral" : "bg-accent";
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={`inline-flex h-9 items-center gap-2.5 whitespace-nowrap text-[14px] ${dimmed ? "text-neutral" : "text-text"}`}
    >
      <span aria-hidden className={`relative h-5 w-9 rounded-full transition-colors ${checked ? on : "bg-neutral-soft"}`}>
        <span
          className={`absolute top-0.5 h-4 w-4 rounded-full bg-white transition-[left] ${checked ? "left-[18px]" : "left-0.5"}`}
        />
      </span>
      {label}
    </button>
  );
}
