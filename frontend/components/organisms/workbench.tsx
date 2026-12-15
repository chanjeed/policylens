"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import * as Tooltip from "@radix-ui/react-tooltip";
import { Activity, ShieldCheck, UserRound } from "lucide-react";
import { Toaster } from "sonner";
import { Button } from "@/components/ui/button";
import "./welcome.css";
import "./copilot.css";
import { DrawerState } from "../providers/providers";
import ContextChat from "./context-chat";
import { X } from "lucide-react";
import { useRef } from "react";
import { createContext, useContext, useEffect, useState, type FormEvent, type ReactNode } from "react";
import Icon from "@/components/atoms/icon";
import { errorText } from "@/lib/presentation";
import { api, ApiError, post } from "@/services/api";
import { accounts, type Account, type Session } from "@/types/workbench";

const Helix = dynamic(() => import("@/components/atoms/helix"), { ssr: false });
const SessionContext = createContext<Session | null>(null);
const sessionKey = ["session"] as const;
export const CaseChatTarget = createContext<HTMLDivElement | null>(null);

export function useWorkbenchSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("A workbench session is required.");
  return session;
}

export default function Workbench({ children, library = false }: { children: ReactNode; library?: boolean }) {
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useContext(DrawerState);
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLElement>(null);
  const isCase = pathname.startsWith("/cases/");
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
  const managesPolicies = !!session?.capabilities.includes("manage_policies");
  const home = managesPolicies ? "/policies" : "/";
  const destination = managesPolicies ? "Policy library" : "Review queue";
  const switching = !!session && managesPolicies !== library;
  const available = !!session && !switching && !busy;

  function dismiss() {
    setOpen(false);
    trigger.current?.focus();
  }

  useEffect(() => {
    if (open && available) drawer.current?.focus({ preventScroll: true });
  }, [open, available, pathname]);

  useEffect(() => {
    if (!open || !available) return;

    function closeOnOutsideClick(event: MouseEvent) {
      const target = event.target;
      if (!(target instanceof Node) || drawer.current?.contains(target) || trigger.current?.contains(target)) return;
      setOpen(false);
    }

    document.addEventListener("click", closeOnOutsideClick, true);
    return () => document.removeEventListener("click", closeOnOutsideClick, true);
  }, [open, available, setOpen]);

  useEffect(() => {
    if (switching && !busy) router.replace(home);
  }, [switching, busy, router, home]);

  async function change(nextAccount: Account | null) {
    setOpen(false);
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
      <Toaster position="bottom-right" />
      <header className="masthead">
        <div className="masthead-content">
          <Link className="wordmark" href={home} aria-label={`PolicyLens ${destination.toLowerCase()}`}>
            <span className="logo-mark"><Icon name="lens" width={22} height={22} /></span>
            <span>PolicyLens</span>
          </Link>
          {session && !busy && (
            <>
              <nav className={managesPolicies ? "primary-nav admin-tabs" : "primary-nav"} aria-label="Workbench">
                <Link href={home} aria-current={pathname === home ? "page" : managesPolicies && pathname.startsWith("/policies/") ? "location" : undefined}>
                  <Icon name={managesPolicies ? "document" : "queue"} /> {destination}
                </Link>
                {managesPolicies && (
                  <Link href="/operations" aria-current={pathname === "/operations" ? "page" : undefined}>
                    <Activity size={16} aria-hidden /> Operations
                  </Link>
                )}
              </nav>
              <div className="session-controls">
                {available && <button type="button" className="button copilot-toggle" ref={trigger}
                  aria-label="Copilot" aria-expanded={open} aria-controls="copilot-drawer" onClick={() => setOpen(!open)}>
                  <Icon name="spark" /><span>Copilot</span>
                </button>}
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
      <main id="main-content" className="workspace" onKeyDown={event => {
        if (open && event.key === "Escape" && drawer.current?.contains(event.target as Node)) dismiss();
      }}>
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        {busy || switching || sessionQuery.isPending ? <p className="panel blank" role="status">Loading workbench…</p> : sessionQuery.isError ? (
          <section className="panel sign-in">
            <h1>Workbench unavailable</h1>
            <p>{errorText(sessionQuery.error)}</p>
            <button className="button" onClick={() => void sessionQuery.refetch()}>Retry</button>
          </section>
        ) : session ? (
          <SessionContext.Provider value={session}>
            <CaseChatTarget.Provider value={target}>
              <div className="workbench-content">{children}</div>
            </CaseChatTarget.Provider>
            <aside id="copilot-drawer" className="copilot-drawer" ref={drawer} hidden={!open}
              tabIndex={-1} aria-labelledby="drawer-title">
              <div className="drawer-heading">
                <h2 id="drawer-title"><Icon name="spark" /> PolicyLens Copilot</h2>
                <Button variant="icon" aria-label="Close Copilot" onClick={dismiss}><X size={18} /></Button>
              </div>
              {isCase ? session.capabilities.includes("copilot")
                ? <div ref={setTarget} className="case-chat-target" />
                : <p>Case questions are available to clinical reviewers only.</p>
                : <ContextChat key={session.account + pathname} pathname={pathname} />}
            </aside>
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
    </>
  );
}
