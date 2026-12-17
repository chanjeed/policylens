# PolicyLens database relationships

This diagram shows all 140 columns across 17 application tables in the [SQLAlchemy models](../../backend/app/database/models/__init__.py) through [migration 0015](../../backend/alembic/versions/0015_user_credentials.py).

Types follow SQLAlchemy’s generic representation. On PostgreSQL, `policy_chunks.embedding` uses `vector` instead of `JSON`. Columns marked `nullable` accept NULL. All others are required. `UK` marks a single-column unique constraint.

Each line is labeled with the foreign key in the child table. Solid lines indicate that the foreign key forms part or all of the child's primary key. Dashed lines indicate that the child has an independent primary key.

```mermaid
erDiagram
    analyses |o..o{ decisions : "analysis_id"
    cases ||..o{ analyses : "case_id"
    cases ||..o{ decisions : "case_id"
    cases ||..o{ documents : "case_id"
    cases ||..o{ information_requests : "case_id"
    cases ||..o{ jobs : "case_id"
    cases ||..o{ reviewer_notes : "case_id"
    cases ||..o{ submissions : "case_id"
    decisions ||--o| feedback_candidates : "decision_id"
    documents |o..o{ information_requests : "document_id"
    patients ||..o{ historical_decisions : "patient_id"
    policy_versions ||--o{ policy_chunks : "edition"
    quality_runs |o..o{ quality_runs : "baseline_id"

    users ||--o| api_auth_state : "account"

    users {
        VARCHAR(64) account PK
        VARCHAR(64) username UK
        VARCHAR(255) password_hash
        VARCHAR(128) label
        VARCHAR(32) role
        VARCHAR(128) provider_id "nullable"
        INTEGER display_order
    }

    api_auth_state {
        VARCHAR(64) account PK, FK "users.account"
        INTEGER generation
        BOOLEAN disabled
    }

    audit_events {
        VARCHAR(36) id PK
        VARCHAR(128) actor_id
        VARCHAR(32) actor_role
        VARCHAR(64) action
        VARCHAR(36) case_id "nullable"
        VARCHAR(40) outcome
        JSON details
        DATETIME created_at
    }

    cases {
        VARCHAR(36) id PK
        VARCHAR(128) provider_id
        VARCHAR(128) external_id "nullable"
        VARCHAR(36) merged_into "nullable"
        VARCHAR(64) assigned_to "nullable"
        JSON separate_from "nullable"
        VARCHAR(128) member_id "nullable"
        VARCHAR(64) service_code "nullable"
        VARCHAR(96) plan_id "nullable"
        VARCHAR(96) policy_id "nullable"
        INTEGER estimated_cost "nullable"
        VARCHAR(16) urgency
        DATETIME received_at
        DATETIME deadline_at
        VARCHAR(32) status
        INTEGER document_version
        JSON intake_editor_ids
        JSON extracted
        JSON missing_fields
    }

    patients {
        VARCHAR(128) id PK
        VARCHAR(128) first_name
        VARCHAR(128) last_name
        DATE birth_date
        VARCHAR(32) gender
    }

    policy_versions {
        VARCHAR(36) id PK
        VARCHAR(180) filename
        BLOB data
        JSON pages
        JSON definition
        VARCHAR(16) status
        VARCHAR(64) error_code "nullable"
        DATETIME lease_until "nullable"
        VARCHAR(200) version_key UK "nullable"
        VARCHAR(200) effective_key UK "nullable"
        DATETIME created_at
        INTEGER revision
        DATETIME index_due_at "nullable"
        BOOLEAN index_error "nullable"
    }

    quality_runs {
        VARCHAR(36) run_id PK
        DATETIME evaluated_at
        JSON summary
        VARCHAR(36) baseline_id FK "quality_runs.run_id, nullable"
        JSON comparison "nullable"
    }

    analyses {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        INTEGER document_version
        JSON result
        DATETIME created_at
    }

    documents {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        VARCHAR(180) filename
        VARCHAR(24) kind
        BLOB data
        VARCHAR(64) sha256
        INTEGER version
        DATETIME created_at
    }

    historical_decisions {
        VARCHAR(128) id PK
        VARCHAR(128) patient_id FK "patients.id"
        VARCHAR(64) service_code
        VARCHAR(256) service_name
        VARCHAR(32) decision
        TEXT reason
        DATETIME decision_date
    }

    jobs {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        INTEGER document_version
        VARCHAR(20) status
        INTEGER attempts
        DATETIME available_at
        DATETIME lease_until "nullable"
        VARCHAR(36) lease_token "nullable"
        VARCHAR(64) error_code "nullable"
        DATETIME created_at
    }

    policy_chunks {
        VARCHAR(36) edition PK, FK "policy_versions.id"
        VARCHAR(128) profile PK
        INTEGER ordinal PK
        INTEGER page
        TEXT body
        JSON embedding
    }

    reviewer_notes {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        VARCHAR(128) account
        VARCHAR(32) role
        TEXT text
        DATETIME created_at
    }

    submissions {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        VARCHAR(128) provider_id
        VARCHAR(24) channel
        VARCHAR(128) request_key
        VARCHAR(64) request_digest
        VARCHAR(128) external_id "nullable"
        DATETIME received_at
    }

    decisions {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        VARCHAR(128) reviewer_id
        VARCHAR(32) reviewer_role
        VARCHAR(32) outcome
        TEXT reason "nullable"
        INTEGER document_version
        BOOLEAN confirmed
        VARCHAR(32) feedback_code "nullable"
        VARCHAR(36) analysis_id FK "analyses.id, nullable"
        VARCHAR(32) signed_recommendation "nullable"
        DATETIME created_at
    }

    information_requests {
        VARCHAR(36) id PK
        VARCHAR(36) case_id FK "cases.id"
        INTEGER document_version
        INTEGER revision
        BOOLEAN clinical
        TEXT message
        DATETIME due_at
        BOOLEAN requires_pdf
        DATETIME sent_at "nullable"
        VARCHAR(128) sent_by "nullable"
        DATETIME answered_at "nullable"
        TEXT response "nullable"
        VARCHAR(36) document_id FK "documents.id, nullable"
    }

    feedback_candidates {
        VARCHAR(36) decision_id PK, FK "decisions.id"
        VARCHAR(16) status
        VARCHAR(64) synthetic_id UK "nullable"
        VARCHAR(64) fixture_digest "nullable"
    }
```

## Reading the relationships

- A case can have many decisions. Each decision belongs to exactly one case and may reference one analysis.
- A decision can have at most one feedback candidate because `feedback_candidates.decision_id` is both the primary key and a foreign key.
- The primary key of `policy_chunks` combines `edition`, `profile`, and `ordinal`. Only `edition` references a policy version.
- A quality run can use one other run as its baseline. Multiple runs can share the same baseline.
- `users.account` is a stable internal ID. `username` is the unique login name. `password_hash` holds an Argon2id hash or a locked marker until provisioning.
- A user can have one session state row. The first login or revocation creates it. Role permissions are defined in [the authentication service](../../backend/app/services/auth.py).
- `audit_events` has no foreign key relationships. The database does not enforce a reference from `audit_events.case_id` to `cases.id`.
