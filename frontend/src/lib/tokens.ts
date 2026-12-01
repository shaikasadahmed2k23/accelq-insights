/** Chart libraries need concrete colour strings; read them from the CSS variables in
 *  styles/tokens.css so the palette still lives in one place. */
export type Token =
  | "bg"
  | "surface"
  | "subtle"
  | "border"
  | "text"
  | "text-muted"
  | "accent"
  | "pass"
  | "fail"
  | "neutral"
  | "neutral-soft";

export function token(name: Token): string {
  return getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();
}
