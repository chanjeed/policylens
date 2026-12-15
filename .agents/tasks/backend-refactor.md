# PolicyLens の業務フローをコードで説明する

W-01〜W-06 完了。新旧の関数差し替えがワーカーに届かない現象を修正前に再現し、修正後は両経路の回帰テストが成功した。全体で600件成功、実モデル用6件は未検証。OpenAPI 定義は一致した。

## Purpose / Big Picture

W-01〜W-06 では受付・判断、審査・抽出、Copilot を並行して修正する。業務上の分岐を workflows に残し、互換処理は入口で扱う。新旧経路での実行、保存順、失敗時の応答をテストし、ガイドと API 定義を照合する。

顧客の質問から実装と合成データのテストを開き、AIの推奨と医師による署名を別々に説明できるようにする。docs/backend/client-qa.md を入口とし、コードの分割自体を成果指標にしない。

## Progress

- [x] 2026-12-15 10:27 UTC 業務フロー5本の移行と入口・互換性の確認。

- [x] 2026-12-15 10:21 UTC レビュー対応。backend/app/services/analysis/pipeline.py の検索と評価を分離し、計測を残して利用側を公開名へ移した。docs/backend/ の説明を照合し、テストからリンク先を検証した。

- [x] 2026-12-15 10:09 UTC 既存の分析・署名の入口とローカルの基準を確認。
- [x] 2026-12-15 10:12 UTC Phase 1〜3で判定、検索、ポリシー登録の境界を抽出し、判定理由と検索順を照合。
- [x] 2026-12-15 10:12 UTC Phase 4〜6で受付、Copilot、権限とマスキングを整理し、個別テストで確認。
- [x] 2026-12-15 10:15 UTC Phase 7〜8で公開関数の参照と説明資料を整理し、全体を検証。

## Surprises & Discoveries

ホストには画像を文字に変換する Tesseract がなく、FAX関連3件が失敗した。既存の policylens-api:issue3-fac60ac でFAXと重複判定の19件が成功した。

## Decision Log

2026-12-15 ユーザー指定で backend/app/workflows/ に実際の制御を集める。公開済みの関数は旧モジュールからも参照可能にし、判定の実装を複製しない。

2026-12-15 Codex。既存の worker と評価コードが import する関数を維持し、実装は業務ごとの所有モジュールに置く。機能ごとに担当を分け、公開名を揃えてから統合する。

## Context and Orientation

移行前は backend/app/services/analysis/pipeline.py の analyze_case が患者書類と保険方針を照合し、backend/app/services/cases/decisions.py の decide が署名を保存する。既存の未コミット変更を引き継ぐ。AIの判定を検証するテストには合成データを使う。

## Plan of Work

backend/app/workflows/ の case_intake.py で受付と再送、case_analysis.py で検索とAI評価、case_decision.py で署名、policy_extraction.py で抽出と保存、copilot.py で質問保護から回答までを順序付ける。APIとワーカーは新しい入口を使う。旧モジュールは個別処理と互換性を担当する。移行前のOpenAPI全40パスのハッシュ、既存587件の成功と実モデル用6件のスキップを比較基準とする。

backend/app/services/analysis/review.py から引用・医療・数量の検証を分ける。retrieval.py で根拠検索、assessment.py でモデル呼び出しを追えるようにする。backend/app/services/policies/extraction.py の抽出とジョブ保存を分ける。backend/app/services/cases/intake.py の受付と再送を整理し、backend/app/agents/copilot/ でツール選択から表示まで、backend/app/privacy/ と backend/app/services/auth.py で保護と権限の順序を示す。分析の内部参照を公開名に移し、docs/backend/ に業務別の説明を作る。

## Concrete Steps

backend ディレクトリで .venv/bin/python -m pytest -q tests/services/analysis を実行し、各担当領域のテストにも同じ方法を使う。全件はリポジトリ直下から次のように実行する。

    docker run --pull=never --rm --network none --read-only --tmpfs /tmp:rw,nosuid,nodev -v "$PWD/backend:/workspace/backend:ro" -v "$PWD/docs/backend:/workspace/docs/backend:ro" -v "$PWD/scripts:/workspace/scripts:ro" -v "$PWD/dataset:/workspace/dataset:ro" policylens-api:issue3-fac60ac python -m pytest -p no:cacheprovider -q --tb=line -rs

## Validation and Acceptance

既存563件についてローカルの失敗を増やさず、OCR対応環境で失敗ゼロを確認する。引用不一致時は unclear、異なる署名者が必要な場合は初回 awaiting_second_review を保つ。固定入力で検索順位、監査内容、AI呼出、判定理由、版を検証する。git diff --check と説明資料のリンク先を確認する。

## Idempotence and Recovery

読み取り専用マウントと一時領域を使うテストは再実行できる。差異が出たら最初に変わった関数の抽出だけを見直す。DB移行や外部APIの呼び出しは行わない。

## Interfaces and Dependencies

analyze_case のキーワード引数と辞書の返却、decide の Decision 返却、既存の API とエラー順序を保持する。既存の Python、pytest、Docker イメージを使う。

## Artifacts and Notes

対象テストは backend/tests/、質問と実装の対応は docs/backend/client-qa.md、検証記録は .agents/tasks/todo.md に置く。

## Outcomes & Retrospective

2026-12-15 業務フロー移行後。backend/tests/test_workflow_entrypoints.py で5つの入口と旧参照の一致を検証。全体で592件成功、実モデル用6件スキップ。固定応答で合成PDF 250件を再生し、移行直前の審査処理と結果・履歴・モデル入力が一致した。OpenAPI全40パスも同一。説明時は docs/backend/README.md の業務別リンクを使用する。

ホストのOCR依存を既存のローカルイメージで満たし、全体で582件成功、6件スキップ。合成症例250件の条件を変えた1,000パターンで判定結果と履歴が一致した。文書分割250件、検索順位と埋め込み呼出200件、OpenAPI全40パスも一致。scripts/check_pipeline_load.py が差し替える2関数の入口を残し、tests/services/analysis/test_pipeline_intake.py で確認した。実モデルによる応答は対象外で、精度に関する結論は出していない。

2026-12-15 初版。各領域の互換性を確認してから説明資料へ反映するため作成。

2026-12-15 検証結果と負荷計測の互換性を追記。署名時の参照情報を追跡できるよう質問集と監査テストを追加した。

2026-12-15 R-01〜R-06。ガイドを全体テストに含めるため実行例を更新した。既存の計測用2関数と旧名の参照を維持し、早期終了と処理期限切れの検証を追加。587件成功、実モデル用6件スキップ。
