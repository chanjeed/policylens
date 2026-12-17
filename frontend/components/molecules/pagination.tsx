import { ChevronLeft, ChevronRight } from "lucide-react";

interface PaginationProps {
  label: string;
  page: number;
  pageSize: number;
  total: number;
  onPageChange: (page: number) => void;
  onPageSizeChange: (size: number) => void;
  disabled?: boolean;
}

export default function Pagination({
  label, page, pageSize, total, onPageChange, onPageSizeChange, disabled,
}: PaginationProps) {
  const last = Math.max(1, Math.ceil(total / pageSize));
  const start = Math.max(1, Math.min(page - 2, last - 4));
  const pages = Array.from({ length: Math.min(last, 5) }, (_, index) => start + index);
  const button = "inline-flex min-h-8 min-w-8 items-center justify-center rounded-md px-1 hover:bg-slate-100 disabled:opacity-40 aria-[current=page]:bg-indigo-600 aria-[current=page]:text-white";
  return (
    <nav aria-label={label} className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 px-3 py-3 text-sm text-slate-600">
      <span role="status" className="tabular-nums">
        Showing {total ? (page - 1) * pageSize + 1 : 0}–{Math.min(total, page * pageSize)} of {total}
      </span>
      <label className="flex items-center gap-2">
        Rows per page
        <select value={pageSize} disabled={disabled} onChange={event => onPageSizeChange(Number(event.target.value))}>
          {[10, 25, 50].map(size => <option key={size}>{size}</option>)}
        </select>
      </label>
      <div className="flex flex-wrap items-center gap-1">
        <button type="button" className={button} aria-label="Previous page" disabled={disabled || page <= 1}
          onClick={() => onPageChange(page - 1)}><ChevronLeft size={16} aria-hidden /></button>
        {pages.map(value => (
          <button type="button" className={button} key={value} aria-label={`Page ${value}`}
            aria-current={page === value ? "page" : undefined} disabled={disabled}
            onClick={() => onPageChange(value)}>{value}</button>
        ))}
        <button type="button" className={button} aria-label="Next page" disabled={disabled || page >= last}
          onClick={() => onPageChange(page + 1)}><ChevronRight size={16} aria-hidden /></button>
      </div>
    </nav>
  );
}
