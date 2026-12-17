# Repository structure

dataset/synthetic_policies/evaluation/feedback/ holds fictional regression PDFs separately from the fixed Core and Edge attachments. The matching catalog is evaluation/feedback_cases.json. backend/app/services/feedback_fixtures.py validates it.

backend/app/workflows/ contains case_intake.py, case_analysis.py, case_decision.py, policy_extraction.py and copilot.py. Start there for control flow. Case data changes and signature rules live in services/cases/intake_records.py and services/cases/decision_rules.py under backend/app/.

docs/backend/ contains English walkthroughs and a client QA index linking functions and tests. Under backend/app/services/, analysis/review.py aggregates outcomes from evidence.py, clinical_rules.py and numeric_rules.py. policies/extraction.py implements drafting strategies, verification.py checks source excerpts and extraction_job.py manages upload persistence. cases/intake_validation.py normalizes submissions. backend/app/agents/copilot/queue_filters.py scopes queue queries before aggregation.

Copilot planning and event delivery live in backend/app/agents/copilot/{sdk,progress,streaming}.py. Both chat surfaces use frontend/hooks/use-copilot-stream.tsx and frontend/services/copilot-stream.ts. See internal/engineering/copilot-checks.md for rollout and tests.

scripts/fax_simulator.py delivers synthetic PDFs to .artifacts/fax/incoming. scripts/fax_watcher.py handles local delivery to the intake API. See README.md for the optional Compose fax profile.

Case review links to the applied PDF through backend/app/routers/review.py and frontend/components/organisms/case-policy-preview.tsx. The browser checks are in frontend/tests/case-policy.mjs.

backend/app/services/policies/lcd_candidates.py scans policy pages and classifies batches. Review is in frontend/components/organisms/policy-editor.tsx and policy-preview.tsx. See internal/design/ai-design.md for limits.

backend/app/observability/resource_monitor.py is the optional host-side Ollama CPU and memory sampler.

Shared API and worker tracing lives in backend/app/observability/telemetry.py. See internal/engineering/phoenix.md for opt-in local Compose setup and diagnostics.

## Purpose

PolicyLens contains the capstone brief and the source and synthetic policy datasets.

## Directory structure

```text
docs/
├── customer/                 # Share this directory only
│   ├── 01-presentation/
│   ├── 02-business/
│   ├── 03-architecture/
│   └── 04-user-guide/
├── backend/                  # Required by the API image and tests
└── user-manual/
    └── screens/
internal/
├── design/
├── engineering/
├── evidence/
├── adr/
└── readiness.md
backend/
├── alembic/
├── app/
│   ├── agents/
│   ├── cli/
│   ├── core/
│   ├── database/
│   ├── dependencies/
│   ├── integrations/
│   ├── libs/
│   ├── observability/
│   ├── presenters/
│   ├── privacy/
│   ├── routers/
│   ├── schemas/
│   ├── services/
│   └── workers/
├── evals/
└── tests/
    ├── agents/
    ├── api/
    ├── bruno/
    ├── bruno-documents/
    ├── bruno-fhir/
    ├── bruno-requests/
    ├── evals/
    ├── integrations/
    ├── observability/
    ├── privacy/
    ├── retrieval/
    └── services/
frontend/
├── app/
│   ├── cases/
│   └── policies/
├── components/
│   ├── atoms/
│   ├── organisms/
│   ├── providers/
│   └── ui/
├── lib/
├── services/
├── tests/
└── types/
ops/
scripts/
├── compose_start.py (interactive inference selection)
├── compose_services.sh (Compose service and loopback port lookup)
├── local_compose.py (installed database adapter)
├── setup_medcpt.py (pinned retrieval checkpoint installation and verification)
├── model_summary.py (running service model settings)
└── test_compose_services.sh (offline routing checks)
dataset/
├── fax_packets/
│   ├── packets/
│   └── pilot/
├── current_lcd/
│   └── current_lcd_csv/
├── historical_decisions/
├── lcd_pdf/
├── member_history/
│   ├── csv/
│   └── fhir/
├── pa_requests/
│   └── generated/
└── synthetic_policies/
    ├── evaluation/
    └── pdf/
```

## Notes

The proposed application and production architecture is documented in [internal/design/architecture.md](../../internal/design/architecture.md). Business workflows, roles, stories, and screens are documented in [internal/design/business.md](../../internal/design/business.md).

The synthetic dataset includes the editable policy source, PDF builder, and indexing manifest. The evaluation directory stores labelled cases and clinical attachments.

The fax dataset contains a deterministic image-only PDF builder, a Vision OCR checker, and the pilot and full packet batches.

The synthetic PA dataset joins local Synthea, policy, and fax inputs and exports portal and FHIR R4 intake payloads, a shared verification manifest, and clinical intake PDFs.

The historical decisions folder contains the deterministic CSV generator and the synthetic decision history.

The member history dataset contains a 2,000-member Synthea cohort with matching CSV and FHIR R4 exports. The fax packets, PA fixtures, and historical decisions now reference this shared cohort.
