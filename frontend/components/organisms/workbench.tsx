"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import dynamic from "next/dynamic";
import * as Tooltip from "@radix-ui/react-tooltip";
import { ShieldCheck, UserRound } from "lucide-react";
import { MotionConfig, motion } from "motion/react";
import { Toaster } from "sonner";
import { Button } from "@/components/ui/button";
import "./welcome.css";
import { createContext, useContext, useState, type FormEvent, type ReactNode } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, ApiError, post } from "@/services/api";
import { accounts, type Account, type Session } from "@/types/workbench";

const Helix = dynamic(() => import("@/components/atoms/helix"), { ssr: false });
const SessionContext = createContext<Session | null>(null);
const sessionKey = ["session"] as const;

export function useWorkbenchSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("A workbench session is required.");
  return session;
}

export default function Workbench({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [account, setAccount] = useState<Account>("intake");
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const sessionQuery = useQuery({
    queryKey: sessionKey,
    queryFn: async ({ signal }) => {
      try {
        return await api<Session>("/api/session", { signal });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null;
        throw error;
      }
    },
  });
  const session = sessionQuery.data;

  async function change(nextAccount: Account | null) {
    setBusy(true);
    setNotice("");
    await queryClient.cancelQueries();
    queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== sessionKey[0] });
    try {
      if (nextAccount) {
        await post("/api/session", { account: nextAccount });
      } else {
        await api("/api/session", { method: "DELETE" });
      }
      queryClient.setQueryData(sessionKey, null);
      await sessionQuery.refetch();
    } catch (error) {
      setNotice(errorText(error));
      await sessionQuery.refetch();
    } finally {
      setBusy(false);
    }
  }

  function signIn(event: FormEvent) {
    event.preventDefault();
    void change(account);
  }

  return (
    <MotionConfig reducedMotion="user">
      <Toaster position="bottom-right" />
      <header className="masthead">
        <div className="masthead-content">
          <Link className="wordmark" href="/" aria-label="PolicyLens review queue">
            <span className="logo-mark"><Icon name="lens" width={22} height={22} /></span>
            <span>PolicyLens</span>
          </Link>
          {session && !busy && (
            <>
              <nav className="primary-nav" aria-label="Workbench">
                <Link href="/"><Icon name="queue" /> Review queue</Link>
              </nav>
              <div className="session-controls">
                <select aria-label="Demo account" value={session.account} onChange={(event) => void change(event.target.value as Account)}>
                  {accounts.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
                </select>
                <Tooltip.Provider>
                  <Tooltip.Root>
                    <Tooltip.Trigger asChild>
                      <Button type="button" variant="icon" aria-label="Sign out" onClick={() => void change(null)}>
                        <Icon name="logout" />
                      </Button>
                    </Tooltip.Trigger>
                    <Tooltip.Portal>
                      <Tooltip.Content sideOffset={6} className="rounded-md bg-slate-900 px-3 py-1 text-xs text-white">Sign out</Tooltip.Content>
                    </Tooltip.Portal>
                  </Tooltip.Root>
                </Tooltip.Provider>
              </div>
            </>
          )}
        </div>
      </header>
      <main id="main-content" className="workspace">
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        {busy || sessionQuery.isPending ? <p className="panel blank" role="status">Loading workbench…</p> : sessionQuery.isError ? (
          <section className="panel sign-in">
            <h1>Workbench unavailable</h1>
            <p>{errorText(sessionQuery.error)}</p>
            <button className="button" onClick={() => void sessionQuery.refetch()}>Retry</button>
          </section>
        ) : session ? (
          <SessionContext.Provider value={session}>
            <motion.div initial={{ opacity: 0, y: 5 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .18 }}>
              {children}
            </motion.div>
          </SessionContext.Provider>
        ) : (
          <section className="welcome">
            <div className="welcome-art">
              <div className="helix-stage"><Helix /></div>
              <div className="welcome-caption">
                <span>Prior authorization</span>
                <h2>Clinical review with<br />AI assistance</h2>
              </div>
            </div>
            <div className="welcome-form">
            <span className="role-icon"><UserRound size={23} /></span>
            <h1>Review workbench</h1>
            <p>Choose a demo account to explore the review process.</p>
            <form className="stack" onSubmit={signIn}>
              <label htmlFor="account">Demo account</label>
              <select id="account" value={account} onChange={(event) => setAccount(event.target.value as Account)}>
                {accounts.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
              </select>
              <Button type="submit">Open workbench <Icon name="arrow" /></Button>
            </form>
            <small><ShieldCheck size={16} /> Demo environment · Synthetic cases only</small>
            </div>
          </section>
        )}
      </main>
    </MotionConfig>
  );
}
