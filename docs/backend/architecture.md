# APIとワーカーの分担

[申請受付](case-lifecycle.md)でAPIが案件と分析依頼を登録し、ワーカーが順番に処理する。利用者が見る推奨には、どの版の資料を使ったかが紐付く。

各業務の順序と分岐は [workflows の5つの入口](README.md) で確認できる。APIはリクエストと権限を確認し、ワーカーは非同期処理の実行を管理する。個別の判定・検索・保存は各サービス、質問への回答に使うツールは Copilot の実装を参照する。

```mermaid
sequenceDiagram
    participant A as 受付API
    participant D as DB
    participant W as ワーカー
    participant R as 医師・審査API
    A->>D: 案件・書類・分析依頼を登録
    W->>D: 依頼を確保し、対象版の書類を読む
    W->>W: 方針を選択し、検索・評価・引用照合
    W->>D: 処理権と版を再確認して分析を保存
    R->>D: 現在版の結果と根拠を参照
    R->>D: 署名・判定状態・監査記録を保存
```

- [`process_once()`](../../backend/app/workers/processor.py#L28) は分析依頼を1件処理する入口。[`snapshot_job()`](../../backend/app/workers/case_analysis.py#L21) が案件と対象版までの書類を揃える。
- [`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) が返すのは審査の推奨と根拠。[`finish_job()`](../../backend/app/workers/case_analysis.py#L73) は古い処理結果を保存せず、現在の分析を案件の書類バージョンに結び付ける。
- [`decide()`](../../backend/app/workflows/case_decision.py#L13) は同じ版の推奨と署名だけを照合する。分析後に書類が変わると、古い版への署名は拒否される。
- [方針PDFの抽出](policy-extraction.md)は別のジョブで動く。案件書類のバージョンと、保険方針の版、編集中の改訂番号を区別する。

[質問別のコードとテスト](client-qa.md)
