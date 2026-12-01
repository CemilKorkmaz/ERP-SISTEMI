/** Tek bir WebSocket bağlantısını uygulama genelinde paylaşır. */

import { createContext, useContext, type ReactNode } from "react";
import { useAuth } from "./auth";
import { useLive, type LiveFeed } from "./live";

const LiveContext = createContext<LiveFeed | null>(null);

export function LiveProvider({ children }: { children: ReactNode }) {
  const { token } = useAuth();
  const feed = useLive(token);
  return <LiveContext.Provider value={feed}>{children}</LiveContext.Provider>;
}

export function useLiveFeed(): LiveFeed {
  const context = useContext(LiveContext);
  if (!context) throw new Error("useLiveFeed, LiveProvider içinde kullanılmalı");
  return context;
}
