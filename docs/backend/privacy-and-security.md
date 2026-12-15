# 個人情報、表示権限、監査記録

このデモは合成データを前提とする。マスキングのテストは、あらゆる実患者データの匿名性を保証するものではない。

## モデルに渡す前の処理

- 審査書類では [`scrub_pages()`](../../backend/app/services/analysis/intake.py#L133) が [`sanitize_text()`](../../backend/app/privacy/sanitization.py#L164) を呼び、既知の識別子や連絡先、氏名などをマスクする。[`_mask_dates()`](../../backend/app/privacy/sanitization.py#L104) は診療日の間隔を保つため基準日からの相対日へ変換し、生年月日を別に扱う。
- Copilotでは [`mask_copilot_text()`](../../backend/app/privacy/sanitization.py#L145) が名簿に基づくマスキングと共通処理を行い、空でない文章にはローカルの固有表現検出を適用する。これは氏名などを識別する処理。保護処理が失敗した場合、対象のモデル呼び出しを中止する。

## 誰が何を表示できるか

[`authenticate()`](../../backend/app/services/auth.py#L111) でセッションの署名、有効期限、失効状態を確認する。アカウントに付与された操作権限と対象案件へのアクセスを確認した上で、[`case_identifiers()`](../../backend/app/routers/case_intake.py#L50) と [`download_original()`](../../backend/app/routers/documents.py#L133) はマスク解除の権限を要求する。看護師の書類レビュー権限だけでは原本を取得できない。

## 最終判断の追跡

[`audit_decision()`](../../backend/app/services/cases/decision_rules.py#L107) が署名者、書類の版、理由の有無、推奨との一致、分析と方針・引用の参照情報をまとめる。[`audit()`](../../backend/app/services/audit.py#L8) は呼び出し元と同じDBトランザクションに追加する。呼び出し元が処理を取り消せば、その監査記録も取り消される。処理時間などを計測する[技術ログ](../../backend/app/observability/telemetry.py)とは目的が異なる。

[質問別のコードとテスト](client-qa.md)
