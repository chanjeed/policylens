# Synthetic evaluation

Run from the repository root after starting the Compose services, including the local model:

```sh
docker compose exec -T api python -m evals.run_extraction --enforce
docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce
docker compose exec -T api python -m evals.run_quality --search-mode both
```

The extraction check generates three portable image-only fax variants. It evaluates the fields that have ground-truth labels and lists unlabelled fields separately. For a local checkout with the optional full cohort, `--cohort-pilot` evaluates ten fax packets using the available cohort labels.

The policy evaluation runs the analysis pipeline on the 200 packaged cases. Labels are synthetic and have no clinical sign-off. The report includes policy and criterion agreement, agreement with the labelled recommendation, citation source validity, labelled citation agreement, clinical page recall at four, unsupported approvals, and elapsed case-processing P95. Citation source validity checks that each quoted passage occurs on the stated page. Gold citation agreement requires the labelled quote on the labelled page.

The comparison uses the same case fixtures, policy versions, and configured embedding model. With a PostgreSQL connection, the FTS arm uses PostgreSQL ranking and pgvector. An offline run with SQLite uses a portable term overlap baseline for the FTS arm, so that result cannot establish PostgreSQL performance. The evaluation uses the same LLM in both arms and measures end-to-end case latency.

Use `--output PATH` to save JSON. Run `--enforce` for each release gate with the full case set. The case and packet limits are diagnostic options. Failed runtime calls appear in `errors`; attempted and evaluated counts make the test coverage visible. These reports do not contain source text, model prompts, or values from the synthetic intake covers.
