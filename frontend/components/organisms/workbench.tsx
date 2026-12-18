"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import dynamic from "next/dynamic";
import * as Tooltip from "@radix-ui/react-tooltip";
import { Activity, Inbox, CircleHelp, ShieldCheck, UserRound } from "lucide-react";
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
import type { DemoAccount, Session } from "@/types/workbench";

const Helix = dynamic(() => import("@/components/atoms/helix"), { ssr: false });
const SessionContext = createContext<(Session & { accounts: DemoAccount[] }) | null>(null);
function LensMascot({ size }: { size: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 48 48" fill="none" strokeLinecap="round">
    <g stroke="#4338ca" strokeWidth="6">
      <path d="M33 33l7 8M12 26Q6 26 4 19M38 26q4 0 6 4" />
      <circle cx="24" cy="22" r="15" fill="#eef2ff" stroke="#4f46e5" />
    </g>
    <path d="M13 12a15 15 0 0 1 12-5" stroke="#918bff" strokeWidth="3" />
    <path d="M18 19v4m12-4v4" stroke="#1e1b4b" strokeWidth="3.6" />
    <path d="M20 27q4 5 8 0" stroke="#1e1b4b" strokeWidth="2.5" />
    <path d="M2 13l3 1M6 7l2 3" stroke="#6366f1" strokeWidth="2" />
  </svg>;
}

const sessionKey = ["session"] as const;
export const CaseChatTarget = createContext<HTMLDivElement | null>(null);
export type LeaveGuard = { canDiscard: () => boolean; hasChanges: () => boolean };
export const LeaveContext = createContext<React.RefObject<LeaveGuard | null> | null>(null);

export function useWorkbenchSession() {
  const session = useContext(SessionContext);
  if (!session) throw new Error("A workbench session is required.");
  return session;
}

function ReviewHelp({ session }: { session: Session }) {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <>
      <button type="button" className="button review-help-toggle" aria-label="Help" aria-haspopup="dialog"
        onClick={() => dialog.current?.showModal()}>
        <CircleHelp size={17} aria-hidden /><span>Help</span>
      </button>
      <dialog ref={dialog} aria-labelledby="help-title"
        className="workflow-help m-auto max-h-[85dvh] w-[min(30rem,92vw)] overflow-y-auto rounded-xl bg-white p-5 shadow-xl backdrop:bg-slate-900/40">
        <div className="flex items-center justify-between gap-2">
          <h2 id="help-title">Keyboard shortcuts</h2>
          <button type="button" className="icon-button" aria-label="Close help" onClick={() => dialog.current?.close()}>
            <X size={18} aria-hidden />
          </button>
        </div>
        <h3 className="font-semibold">Review queue</h3>
        <p><kbd>/</kbd> Focus search outside input fields when intake is closed. Turn this shortcut on or off in Queue help.</p>
        <p><kbd>Esc</kbd> Clear the search text and keep other filters.</p>
        <h3 className="font-semibold">Case panels</h3>
        <p>Focus a panel button with <kbd>Tab</kbd>. Use <kbd>←</kbd> or <kbd>→</kbd> to move between buttons.</p>
        <p><kbd>Home</kbd> and <kbd>End</kbd> move to the first and last buttons.</p>
        <p><kbd>Enter</kbd> or <kbd>Space</kbd> opens the focused panel.</p>
        <h3 className="font-semibold">Deadlines</h3>
        <p>Queue updates and decision deadlines use UTC. Overdue means the deadline has passed or has just been reached.</p>
        {session.capabilities.includes("review_documents") && (
          <>
            <h3 className="font-semibold">Reviewing evidence</h3>
            <p>Use Policy &amp; evidence to check the source pages. Needs attention shows criteria marked Not met or Unclear. Human review shows the decision status.</p>
          </>
        )}
        <p><kbd>Esc</kbd> Close help.</p>
      </dialog>
    </>
  );
}

export default function Workbench({ children, inbox = false, library = false }: { children: ReactNode; inbox?: boolean; library?: boolean }) {
  const guard = useRef<LeaveGuard>(null);
  useEffect(() => {
    function beforeUnload(event: BeforeUnloadEvent) {
      if (!guard.current?.hasChanges()) return;
      event.preventDefault();
      event.returnValue = true;
    }
    function followLink(event: MouseEvent) {
      if (!guard.current || event.defaultPrevented || event.button !== 0 || event.metaKey ||
        event.ctrlKey || event.shiftKey || event.altKey || !(event.target instanceof Element)) return;
      const link = event.target.closest("a");
      if (!link || link.target === "_blank" || link.hasAttribute("download") ||
        link.origin !== location.origin || (link.pathname === location.pathname && link.search === location.search)) return;
      if (!guard.current.canDiscard()) {
        event.preventDefault();
        event.stopPropagation();
      }
    }
    function traverse(event: Event) {
      const navigation = event as Event & { navigationType: string; destination: { sameDocument: boolean } };
      if (navigation.navigationType === "traverse" && navigation.destination.sameDocument &&
        event.cancelable && guard.current && !guard.current.canDiscard()) event.preventDefault();
    }
    const navigation = (window as Window & { navigation?: EventTarget }).navigation;
    navigation?.addEventListener("navigate", traverse);
    window.addEventListener("beforeunload", beforeUnload);
    document.addEventListener("click", followLink, true);
    return () => {
      navigation?.removeEventListener("navigate", traverse);
      window.removeEventListener("beforeunload", beforeUnload);
      document.removeEventListener("click", followLink, true);
    };
  }, []);
  const router = useRouter();
  const pathname = usePathname();
  const [open, setOpen] = useContext(DrawerState);
  const [target, setTarget] = useState<HTMLDivElement | null>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const drawer = useRef<HTMLElement>(null);
  const isCase = pathname.startsWith("/cases/");
  const queryClient = useQueryClient();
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
  const usernames = useQuery({
    queryKey: ["demo-usernames"],
    enabled: session === null && !busy && !sessionQuery.isError,
    queryFn: ({ signal }) => api<string[]>("/api/demo-usernames", { signal }),
  });
  const choices = usernames.isSuccess ? usernames.data : [];
  const directory = useQuery({
    queryKey: ["demo-accounts", session?.account],
    enabled: !!session && !busy && !sessionQuery.isError && ["intake", "nurse", "physician"].includes(session.role),
    queryFn: ({ signal }) => api<DemoAccount[]>("/api/demo-accounts", { signal }),
  });
  const accounts = Array.isArray(directory.data) ? directory.data : [];
  const paused = !!session && sessionQuery.isError && (sessionQuery.error instanceof TypeError ||
    (sessionQuery.error instanceof ApiError && sessionQuery.error.status >= 500));
  useEffect(() => {
    if (!paused) return;
    document.querySelectorAll<HTMLDialogElement>(".workbench-content dialog[open]").forEach(dialog => dialog.close());
    setOpen(false);
  }, [paused, setOpen]);
  const managesPolicies = !!session?.capabilities.includes("manage_policies");
  const home = managesPolicies ? "/policies" : "/";
  const destination = managesPolicies ? "Policy library" : "Review queue";
  const switching = !!session && managesPolicies !== library;
  const available = !!session && !switching && !busy && !paused;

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

  async function change(username: string | null) {
    if (guard.current && !guard.current.canDiscard()) return;
    setOpen(false);
    setBusy(true);
    setNotice("");
    await queryClient.cancelQueries();
    queryClient.removeQueries({ predicate: ({ queryKey }) => queryKey[0] !== sessionKey[0] });
    try {
      if (username) {
        await post("/api/session", { username });
      } else {
        await api("/api/session", { method: "DELETE" });
      }
      queryClient.setQueryData(sessionKey, null);
    } catch (error) {
      setNotice(username && error instanceof ApiError && error.status === 401
        ? "This demo account is unavailable." : errorText(error));
    } finally {
      await sessionQuery.refetch();
      setBusy(false);
    }
  }

  function signIn(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const username = new FormData(event.currentTarget).get("username");
    if (typeof username === "string" && choices.includes(username)) void change(username);
  }

  return (
    <div className={available ? "workbench-scroll" : undefined}>
      <Toaster position="top-left" />
      <header className="masthead">
        <div className="masthead-content">
          <Link className="wordmark" href={home} aria-label={`PolicyLens ${destination.toLowerCase()}`}>
            <span className="logo-mark"><Icon name="lens" width={22} height={22} /></span>
            <span>PolicyLens</span>
          </Link>
          {session && !busy && (
            <>
              <nav className="primary-nav" aria-label="Workbench">
                <Link href={home} aria-current={pathname === home && !inbox ? "page" : managesPolicies && pathname.startsWith("/policies/") ? "location" : undefined}>
                  <Icon name={managesPolicies ? "document" : "queue"} /> {destination}
                </Link>
                {managesPolicies ? (
                  <Link href="/operations" aria-current={pathname === "/operations" ? "page" : undefined}>
                    <Activity size={16} aria-hidden /> Operations
                  </Link>
                ) : (
                  <Link href="/?view=inbox" aria-current={inbox ? "page" : undefined}>
                    <Inbox size={16} aria-hidden /> {session.role === "provider" ? "Provider inbox" : "Request drafts"}
                  </Link>
                )}
              </nav>
              <div className="session-controls">
                {available && !library && <ReviewHelp session={session} />}
                <span className="session-user" title={session.account}>{session.account}</span>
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
      <main id="main-content" tabIndex={-1} className="workspace" onKeyDown={event => {
        if (open && event.key === "Escape" && drawer.current?.contains(event.target as Node)) dismiss();
      }}>
        {notice && <p className="error-panel" role="alert">{notice}</p>}
        {paused && (
          <div role="alert" className="error-panel">
            <p>Could not verify your session. Work is paused. Retry to resume.</p>
            <button type="button" className="button" disabled={sessionQuery.isFetching} onClick={() => void sessionQuery.refetch()}>Retry session</button>
          </div>
        )}
        {busy || switching || sessionQuery.isPending ? <p className="panel blank" role="status">Loading workbench…</p> : sessionQuery.isError && !paused ? (
          <section className="panel sign-in">
            <h1>Workbench unavailable</h1>
            <p>{errorText(sessionQuery.error)}</p>
            <button className="button" onClick={() => void sessionQuery.refetch()}>Retry</button>
          </section>
        ) : session ? (
          <SessionContext.Provider value={{ ...session, accounts }}>
            <CaseChatTarget.Provider value={target}>
              <LeaveContext.Provider value={guard}>
                <div key={session.account} className="workbench-content" hidden={paused} inert={paused}>{children}</div>
              </LeaveContext.Provider>
            </CaseChatTarget.Provider>
            {available && <button type="button" className="copilot-toggle" ref={trigger}
              aria-label="Copilot" title="Ask Copilot" aria-expanded={open} aria-controls="copilot-drawer" onClick={() => setOpen(!open)}>
              <LensMascot size={40} /><span>Copilot</span>
            </button>}
            <aside id="copilot-drawer" className="copilot-drawer" ref={drawer} hidden={!open || paused}
              tabIndex={-1} aria-labelledby="drawer-title" onBlur={event => {
                const next = event.relatedTarget;
                if (next instanceof Node && next !== trigger.current && !event.currentTarget.contains(next)) setOpen(false);
              }}>
              <div className="drawer-heading">
                <h2 id="drawer-title"><LensMascot size={30} /><span><span className="sr-only">PolicyLens </span>Copilot</span></h2>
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
            <p>Choose a username to sign in to the demo.</p>
            <form className="stack" method="post" onSubmit={signIn}>
              <label htmlFor="username">Username</label>
              <select id="username" name="username" disabled={!choices.length} required>
                {choices.map(name => <option key={name} value={name}>{name}</option>)}
                {!choices.length && <option value="">{usernames.isPending ? "Loading usernames…" :
                  usernames.isError ? "Could not load usernames" : "No demo accounts available"}</option>}
              </select>
              {usernames.isError && <Button type="button" onClick={() => void usernames.refetch()}>Retry</Button>}
              <Button type="submit" disabled={!choices.length}>Sign in <Icon name="arrow" /></Button>
            </form>
            <small><ShieldCheck size={16} /> Demo environment · Synthetic cases only</small>
            </div>
          </section>
        )}
      </main>
    </div>
  );
}
