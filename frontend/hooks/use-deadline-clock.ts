import { useEffect, useReducer } from "react";

export function useDeadlineClock() {
  const [, refresh] = useReducer((tick: number) => tick + 1, 0);
  useEffect(() => {
    const timer = window.setInterval(refresh, 30_000);
    document.addEventListener("visibilitychange", refresh);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [refresh]);
  // A refetch can replace the deadline between ticks.
  return Date.now();
}
