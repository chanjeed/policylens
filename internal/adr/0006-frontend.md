# ADR 6. Review workbench

## Prototype Decision

**Status** — Accepted.

Use Next.js App Router and TypeScript for the queue and case details. Shared layouts, loading states and error handling reduce routing work compared with assembling a Vite application. FastAPI enforces case access and signatures.

![Review workbench with the case queue and case details](../../docs/user-manual/screens/workbench.png)

*Synthetic prototype case.* Use the queue to select a case, then review its details before taking action.

## Production Proposal

**Status** — Proposed on 2026-12-16.

Retain Next.js and integrate enterprise SSO through Microsoft Entra ID. Map identities to approved application roles and enforce access in FastAPI. Central identity management introduces a dependency on the payer’s identity provider. Exclude patient responses from shared caches.

### Production validation criteria

Test expired sessions, account switching, role changes and direct API access. Confirm sign-out clears case data and another user cannot recover it from browser or server caches.

### Migration strategy

Pilot SSO with test identities, verify role mappings and expand by group. Restore the prior approved identity configuration on failure. Keep demo accounts out of production.

## References

[Architecture](../design/architecture.md) · [Production plan](../design/production-plan.md)
