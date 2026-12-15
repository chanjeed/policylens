# Copilotの質問から回答まで

## 案件について質問した場合

[`run()`](../../backend/app/workflows/copilot.py#L11) から処理を追う。[`protect_questions()`](../../backend/app/agents/copilot/agent.py#L51) は現在の質問と前の質問を個別に保護する。文書内の指示に似た入力を検出すると、現在の質問は処理を中止し、前の質問ならその文脈を除外する。

[`choose_tools()`](../../backend/app/agents/copilot/agent.py#L63) ではモデルがツールを選ぶ。通常の経路とAgents SDKの経路があり、[`_run_read_tools()`](../../backend/app/workflows/copilot.py#L25) が選択結果に従ってローカルの参照処理を呼ぶ。ここに医師の署名を登録するツールはない。

## 引用付き回答はどこから来るか

[`retrieve()`](../../backend/app/workflows/copilot.py#L47) は現在版の分析と案件に属する書類IDを確認し、臨床記録と方針を分けて検索する。候補がない場合は審査基準の結果を使う。候補があればモデルが番号を選び、[`verified_excerpts()`](../../backend/app/agents/copilot/agent.py#L184) が番号と原文を検証する。

存在しない参照番号は拒否する。回答文が候補の一文と一致しない場合は候補本文を使う。臨床記録の引用には文書IDとページを添える。

## 回答できない場合と返却前の確認

モデルの停止や不正な参照番号などで `AnalysisUnavailable` が発生すると、ルーターの [`_answer()`](../../backend/app/routers/copilot.py#L121) は引用なしの再試行案内を用意する（`mode="fallback"`、`citations=[]`）。

通常の回答でも再試行案内でも、返却前にセッションを再認証する。質問時と同じ利用者・権限を確認できない場合は `401`、案件を再取得して文書版や会員IDが変わっていた場合や、別の案件に統合されていた場合は `409` で回答を拒否し、理由を監査記録に残す。確認を通過すると、質問の分類、文書版、引用数、応答モードを監査記録に残してから返す。再試行案内の分類は `unavailable` となる。

## 一覧について質問した場合

「期限が迫っている迅速案件は何件か」などの質問では [`execute()`](../../backend/app/agents/copilot/queue_query.py#L96) を開く。[`case_filters()`](../../backend/app/agents/copilot/queue_filters.py#L164) で参照範囲や案件条件、[`time_filters()`](../../backend/app/agents/copilot/queue_filters.py#L198) で期限や日時条件を組み立ててから、検索と集計を行う。

[個人情報と権限](privacy-and-security.md) ・ [質問別のコードとテスト](client-qa.md)
