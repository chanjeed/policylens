import type { SVGProps } from "react";

const paths = {
  lens: <><circle cx="10.5" cy="10.5" r="6.5" /><path d="m15.5 15.5 4.5 4.5M10.5 7.5v6m-3-3h6" /></>,
  queue: <><rect x="4" y="5" width="16" height="14" rx="2" /><path d="M8 9h8m-8 3h8m-8 3h5" /></>,
  plus: <path d="M12 5v14M5 12h14" />,
  refresh: <><path d="M20 11a8 8 0 1 0-2 6m2-11v5h-5" /></>,
  arrow: <path d="M5 12h13m-5-5 5 5-5 5" />,
  back: <path d="M19 12H6m5-5-5 5 5 5" />,
  search: <><circle cx="10.5" cy="10.5" r="5.5" /><path d="m15 15 4 4" /></>,
  clock: <><circle cx="12" cy="12" r="8" /><path d="M12 8v4l3 2" /></>,
  document: <><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8zM14 3v5h5M8 12h8m-8 4h6" /></>,
  spark: <path d="M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5z" />,
  logout: <><path d="M10 4H5v16h5m3-13 5 5-5 5m-5-5h10" /></>,
  close: <path d="m6 6 12 12M18 6 6 18" />,
} as const;

export default function Icon({ name, ...props }: { name: keyof typeof paths } & SVGProps<SVGSVGElement>) {
  return (
    <svg aria-hidden="true" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" {...props}>
      {paths[name]}
    </svg>
  );
}
