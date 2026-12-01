import { Card } from "../components/Card";

export function PlaceholderPage({ title }: { title: string }) {
  return (
    <Card className="py-16 text-center">
      <p className="text-[15px] font-medium text-text">{title}</p>
      <p className="mt-1 text-[13px] text-muted">Coming in next phase</p>
    </Card>
  );
}
