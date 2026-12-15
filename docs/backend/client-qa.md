# クライアントの質問から実装を開く

中央のリンクで判断条件を示し、右のリンクで合成データの入力と期待結果を確認する。全体の流れとテスト実行方法は[業務別ガイド](README.md)を参照。

| 質問 | コード | テストで示せること |
|---|---|---|
| 同じ申請が再送されたら？ | [`replay_submission()`](../../backend/app/services/cases/intake_records.py#L34) | [変更された緊急度を同じ再送として扱わない](../../backend/tests/services/cases/test_intake_receipts.py#L44 "test_legacy_fax_retry_uses_original_reference_but_rejects_changed_urgency") |
| FAXとポータルの重複は？ | [`reconcile_fax()`](../../backend/app/services/cases/duplicates.py#L54) | [OCR後に同じ案件と照合](../../backend/tests/services/cases/test_content_duplicates.py#L49 "test_fax_first_real_ocr_and_portal_without_reference") |
| 迅速に切り替えたら期限は？ | [`_deadline()`](../../backend/app/services/cases/intake_records.py#L62) | [元の受付から短縮](../../backend/tests/services/cases/test_intake_receipts.py#L15 "test_expedited_update_shortens_original_deadline_and_only_changes_queue_once") |
| PDFの別の基準に書かれた書類も必要？ | [`verify_suggestions()`](../../backend/app/services/policies/verification.py#L52) | [引用文単位で確認](../../backend/tests/services/policies/test_policy_extraction.py#L111 "test_wrong_criterion_on_same_page_does_not_receive_document") |
| 古い抽出処理が遅れて完了すると最新の内容が上書きされる？ | [`save_draft()`](../../backend/app/services/policies/extraction_job.py#L90) | [再取得後の処理と下書きを保護](../../backend/tests/services/policies/test_extraction_job.py#L16 "test_expired_worker_cannot_overwrite_new_claim") |
| 方針を更新すると過去の結果も変わる？ | [`effective_policies()`](../../backend/app/services/policies/search.py#L109) | [適用版と過去の結果を確認](../../backend/tests/services/policies/test_policy_library.py#L135 "test_worker_sees_current_version_and_preserves_old_results") |
| 適用方針がない場合もAIを呼ぶ？ | [`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) | [評価を行わず手動確認](../../backend/tests/services/analysis/test_pipeline_intake.py#L13 "test_fax_observed_before_missing_policy_stops_review") |
| 患者書類と方針はどちらが先？ | [`retrieve()`](../../backend/app/services/analysis/retrieval.py#L30) | [患者側の根拠を先に確認](../../backend/tests/retrieval/test_analysis_workflow.py#L47 "test_policy_lookup_only_after_clinical_match") |
| AIは別の基準の文章を引用できる？ | [`validate_path()`](../../backend/app/services/analysis/evidence.py#L21) | [引用範囲を制限](../../backend/tests/services/analysis/test_analysis.py#L128 "test_model_cannot_cite_a_passage_from_another_criterion") |
| 回数が足りないのにAIが充足と答えたら？ | [`count_supported()`](../../backend/app/services/analysis/numeric_rules.py#L14) | [判定変更の理由を確認](../../backend/tests/evals/test_decision_trace.py#L12 "test_pipeline_reports_count_override_without_exposing_the_cited_passage") |
| 代替条件の一方が充足したら？ | [`validate_criteria()`](../../backend/app/services/analysis/review.py#L29) | [条件ごとの判定を集約](../../backend/tests/services/analysis/test_analysis.py#L143 "test_alternative_requires_verified_evidence_and_all_paths_for_a_negative") |
| 根拠に曖昧な否定が含まれたら？ | [`finalize_review()`](../../backend/app/services/analysis/review.py#L123) | [追加確認を要求](../../backend/tests/services/analysis/test_evidence_priority.py#L37 "test_positive_with_ambiguous_negation_requires_corroboration") |
| 誰が高額案件を確定する？ | [`decide()`](../../backend/app/workflows/case_decision.py#L14) | [別の医師の署名を確認](../../backend/tests/services/cases/test_core.py#L178 "test_high_cost_case_needs_distinct_physicians_on_current_version") |
| 署名の監査記録には何を残す？ | [`audit_decision()`](../../backend/app/services/cases/decision_rules.py#L192) | [引用先と理由の有無を確認](../../backend/tests/services/cases/test_decision_audit.py#L15 "test_signature_records_references_only") |
| Copilotの引用番号が不明なら？ | [`verified_excerpts()`](../../backend/app/agents/copilot/agent.py#L184) | [無効な選択を拒否](../../backend/tests/agents/test_copilot_sources.py#L55 "test_unknown_source_invalidates_entire_selection") |
| 一覧の集計にも権限が適用される？ | [`case_filters()`](../../backend/app/agents/copilot/queue_filters.py#L164) | [参照可能な母集団で集計](../../backend/tests/agents/test_queue_query.py#L79 "test_scoped_totals_before_pagination_and_masked_references") |
| モデルに識別子が渡る？ | [`sanitize_text()`](../../backend/app/privacy/sanitization.py#L164) | [合成データの送信内容を確認](../../backend/tests/privacy/test_privacy.py#L101 "test_model_transports_and_audits_never_see_direct_identifiers") |
| 誰が識別情報を見られる？ | [`case_identifiers()`](../../backend/app/routers/case_intake.py#L50) | [権限別に表示を確認](../../backend/tests/api/test_api.py#L305 "test_unmasking_is_limited_to_entitled_role") |
| 処理を取り消したとき監査記録は？ | [`audit()`](../../backend/app/services/audit.py#L8) | [取引と監査の整合性を確認](../../backend/tests/privacy/test_privacy_boundaries.py#L42 "test_audit_lifetime_follows_the_calling_transaction") |
