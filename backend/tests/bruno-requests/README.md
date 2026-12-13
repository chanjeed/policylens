# Information request contract checks

Run `bru run --env local --env-var baseUrl=http://127.0.0.1:33282 --bail` from this directory against a disposable loopback demo. Keep Bruno’s in-memory cookie jar enabled. Each run adds a synthetic case with a written reply. Pytest and Playwright also exercise the required PDF path and the review worker. The scenarios follow the state transitions in order and use explicit boundary values for access, revision and response errors.
