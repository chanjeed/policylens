# Policy library contract tests

Add `--env-var copyEdition=yes` to the reviewed run to copy the published fixture before retirement. Run this separately from `newVersion=yes` because each scenario expects the next draft to be version 2.

Add `--env-var newVersion=yes` to the reviewed administrator run to upload an additional draft from the retired test edition. This leaves the new upload in the disposable library.

On a disposable local stack, add `--env-var deleteTestEdition=yes` to the administrator run to permanently delete the uploaded draft or retired edition at the end. Deletion is skipped by default.

Use a disposable local API with demo accounts, its worker and the two local Ollama models running. The collection adds one synthetic policy per administrator run. It only changes the uploaded record and never saves credentials. Keep Bruno's in-memory cookie jar enabled.

Run from `backend/tests/bruno` in order, with the CLI or the collection runner. Stop on the first failure. Override `baseUrl` for a different loopback port.

The collections use username-only login with `POLICYLENS_DEMO_ACCOUNTS=1`. The username list is available before login. The account directory requires a session.

    bru run --env local --bail --env-var account=nurse
    bru run --env local --bail

The nurse run checks case access and rejection by the library, then stops. The administrator run checks case isolation, uploads a synthetic PDF, waits for extraction, tests the search and saves a draft. It exercises retry once if extraction reports a recoverable error. To test this branch, start with generation unavailable and restore it before the retry. The test plan is `BRUNO-TEST`. Each upload's UUID is its policy ID.

Publication and retirement are opt-in. Compare [the cataract PDF](../../../dataset/synthetic_policies/pdf/SYN-002_v1_Cataract_Extraction.pdf) with the [fixed test definition](08-put-policy/save.bru) before running the full sequence. Only approve it for this isolated test plan. This run creates another copy and retires it after publication.

    bru run --env local --bail --env-var reviewed=yes

The folders group requests by HTTP method and path. Requests use the latest revision returned by the API. The fixed examples cover status, permissions, payload and state errors. Pytest covers additional combinations. PICT is unavailable locally, so these cases use explicit boundary values.
