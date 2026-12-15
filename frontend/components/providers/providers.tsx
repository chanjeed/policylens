"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { createContext, useState, type ReactNode } from "react";

export const DrawerState = createContext<[boolean, (open: boolean) => void]>([false, () => {}]);

export default function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(() => new QueryClient({
    defaultOptions: {
      queries: { retry: false, gcTime: 0, refetchOnWindowFocus: true },
    },
  }));

  const drawer = useState(false);
  return <QueryClientProvider client={client}><DrawerState.Provider value={drawer}>{children}</DrawerState.Provider></QueryClientProvider>;
}
