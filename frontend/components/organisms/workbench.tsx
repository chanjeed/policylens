"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { createContext, useContext, useState, type FormEvent, type ReactNode } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, ApiError, post } from "@/services/api";
import { accounts, type Account, type Session } from "@/types/workbench";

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
    <>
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
                <button type="button" className="icon-button" aria-label="Sign out" title="Sign out" onClick={() => void change(null)}>
                  <Icon name="logout" />
                </button>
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
          <SessionContext.Provider value={session}>{children}</SessionContext.Provider>
        ) : (
          <section className="panel sign-in">
            <h1>Review workbench</h1>
            <p>Choose a demo account to work with synthetic cases.</p>
            <form className="stack" onSubmit={signIn}>
              <label htmlFor="account">Demo account</label>
              <select id="account" value={account} onChange={(event) => setAccount(event.target.value as Account)}>
                {accounts.map(({ id, label }) => <option key={id} value={id}>{label}</option>)}
              </select>
              <button type="submit" className="button primary">Open workbench <Icon name="arrow" /></button>
            </form>
          </section>
        )}
      </main>
    </>
  );
}
