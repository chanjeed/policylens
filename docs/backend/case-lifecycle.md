# 申請から最終判断まで

## 同じ申請が再度届いたら

ポータルとFHIRは [`intake_json()`](../../backend/app/workflows/case_intake.py#L21)、FAXは [`intake_fax()`](../../backend/app/workflows/case_intake.py#L32) を通り、[`_record_intake()`](../../backend/app/workflows/case_intake.py#L57) に合流する。まず提出元・経路・受付キーから既存の受領記録を調べる。同じ再送なら元の案件を返す。キーを別の内容に流用すると原則 `submission_key_reused` となる。旧形式のFAXには既存の照合方法も残る。

別の提出が同じ案件に属するかは [`candidates()`](../../backend/app/services/cases/content_match.py#L49) で照合する。対象者、サービス、診療日などから候補を絞り、提供者情報、診断コード、PDF、数量・費用の矛盾を確認する。[`automatic_match()`](../../backend/app/services/cases/content_match.py#L101) は候補が一つで自動関連付けの条件を満たす場合だけ採用する。FAXは文字認識後に [`reconcile_fax()`](../../backend/app/services/cases/duplicates.py#L54) で照合する。

## 書類と期限が変わったら

[`apply_submission()`](../../backend/app/services/cases/intake_records.py#L85) は既存の未確定案件に新しい書類や項目変更があれば書類の版を進める。重複書類だけで項目にも変更がなければ版は進まない。[`_record_intake()`](../../backend/app/workflows/case_intake.py#L57) は分析が必要な場合にジョブを登録し、その後に受領記録を保存する。

[`_deadline()`](../../backend/app/services/cases/intake_records.py#L62) は最初の受付時刻から標準168時間、迅速72時間で期限を計算する。[`_shorten_deadline()`](../../backend/app/workers/case_analysis.py#L45) では、抽出された緊急度が迅速を示し、信頼度が0.85以上の場合に期限を短縮する。一般の抽出項目で使う0.82とは別の条件。

FAXの標準受付は期限計算の初期値。職員向け画面では解析中は Pending、緊急度が読めなければ Not detected、迅速指定が0.85未満なら Possible expedited と表示する。受付担当者が緊急度欄を確認し、Standard または Expedited を選んで保存する。確認前は期限を変更しない。迅速の確定後も初回受領から計算する。

## 誰が確定するか

[`decide()`](../../backend/app/workflows/case_decision.py#L14) でロールを確認し、未処理の追加依頼、受付編集者本人の署名、古い版、確定済みの案件をチェックする。AIの承認推奨に一致する承認だけは理由を省略できる。看護師は [`nurse_approval_blocker()`](../../backend/app/services/cases/decision_rules.py#L123) が返す制限がなく、ADR 9 の条件 を満たす案件の承認に限り署名できる。

[`_requires_second_review()`](../../backend/app/services/cases/decision_rules.py#L94) は申請の見積額とサービス設定額の大きい方を閾値と比較する。既定値は10,000で、同額以上が対象。初回は `awaiting_second_review` となり、[`check_signatures()`](../../backend/app/services/cases/decision_rules.py#L55) が別の医師と同一の判定結果を要求する。

`POLICYLENS_DEMO_ACCOUNTS=1` では20コードに申請1件あたりの仮の金額を設定している。見積額なしで二次審査を試すには、Request form で人工膝関節置換術（`SYN-SVC-003`、25,000）または脊椎固定術（`SYN-SVC-012`、40,000）を申請し、Physician の署名後に Second physician で同じ案件を開く。腰椎MRI（`SYN-SVC-001`、1,500）は既定の閾値では初回署名で確定する。`POLICYLENS_SERVICE_COSTS` を指定するとデモ金額表全体を置き換える。

[質問別のコードとテスト](client-qa.md)
