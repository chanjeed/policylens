# 保険方針のPDFから適用版まで

## 古い抽出処理が遅れて完了したら

担当者が [`edit()`](../../backend/app/routers/policies.py#L176) で編集できるのは下書き（`draft`）だけ。抽出中（`extracting`）は編集できない。

[`process_policy_once()`](../../backend/app/workflows/policy_extraction.py#L12) は [`claim_upload()`](../../backend/app/services/policies/extraction_job.py#L30) で未処理か処理期限が切れた1件を確保し、DBのロックを解放してからPDFを読む。期限切れで別のワーカーが処理を引き継ぐと改訂番号が変わる。先のワーカーが遅れて完了しても、[`save_draft()`](../../backend/app/services/policies/extraction_job.py#L90) は取得時と改訂番号が異なる結果を破棄する。

## どの文章を審査基準にするか

[`extract_policy()`](../../backend/app/workflows/policy_extraction.py#L53) が資料の種類と長さから処理を選ぶ。

- 公開資料や長い資料では、候補文を分けて分類する。[`verify_excerpts()`](../../backend/app/services/policies/verification.py#L80) がPDF本文にある文章かを検証し、元のページ番号と組み合わせる。
- ページから直接候補を作る場合、[`verify_suggestions()`](../../backend/app/services/policies/verification.py#L52) が指定ページと原文を照合する。必要書類の名称は、その基準の引用文に含まれるものだけを残す。

読めるページが残っていれば、提案の生成が失敗しても編集できる下書きになる。読めるページがない場合は `failed`。確認・公開は別の操作で、[`publish()`](../../backend/app/services/policies/library.py#L82) が定義と版・適用日の重複を確認する。

## 申請にどの版を使うか

[`effective_policies()`](../../backend/app/services/policies/search.py#L109) がプランと受付日を基に方針IDごとの有効版を絞る。その後に [`select_policy()`](../../backend/app/services/policies/match.py#L15) がサービス、指定されたID、版を照合する。この順序により、新しい版から消えたコードを古い版で拾うことを防ぐ。候補が複数残る場合も自動で一つには決めない。

[AI審査](ai-analysis.md) ・ [質問別のコードとテスト](client-qa.md)
