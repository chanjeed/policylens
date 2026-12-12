import { label, tone } from "@/lib/presentation";

export default function Badge({ value, fallback }: { value?: string | null; fallback?: string }) {
  return <span className={`badge badge-${tone(value)}`}>{label(value, fallback)}</span>;
}
