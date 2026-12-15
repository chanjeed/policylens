# Copilot の動作確認

## Single Agent と SSE の切り替え

### 2026-12-15 のローカルデモ

この環境では `policylens-quality-1215-api-1` がループバックの 8000 と 3000 を公開する。`policylens-quality-1215-frontend-1` は API とネットワーク名前空間を共有する。通常の Compose 構成と異なるため、既存の DB やネットワークを停止しない。画面は http://127.0.0.1:3000 、確認先は /api/health。初回はデモアカウントで再ログインする。

Phase 1〜4 の反映で DB を 0011 から 0013_decision_feedback に移行した。移行前のバックアップは DB コンテナのデータ領域内の `$PGDATA/quality-pre-0013.UVErTY/db.dump`。旧版へのアプリ切替時は追加テーブル・列を保持し、DBを巻き戻さない。既存デモでは[評価ガイド](../backend/evals/README.md)の `docker compose exec -T api` を `docker exec policylens-quality-1215-api-1` に読み替える。

旧版に戻す際は利用者に中断を知らせ、新画面、新 API の順に停止してから旧 API、旧画面を起動する。ポートを共用するため両版を同時起動しない。

    docker stop policylens-quality-1215-frontend-1 policylens-quality-1215-api-1
    docker start policylens-ner-1215-api-1
    docker start policylens-ner-1215-frontend-1

Phase 1〜4 に戻す場合も、先に旧版の両コンテナを停止する。

    docker stop policylens-ner-1215-frontend-1 policylens-ner-1215-api-1
    docker start policylens-quality-1215-api-1
    docker start policylens-quality-1215-frontend-1

復帰時も旧画面と旧 API を停止してから新 API、新画面の順で起動する。両ポートの /api/health を確認し、画面で OpenAI 表示を確認する。セッションは再認証する。コンテナを削除した場合はシークレットを再供給する必要がある。

案件分析は `policylens-openai-eval-1215-worker-1` で実行する。[合成専用の送信条件](openai-demo.md)を満たす場合は OpenAI gpt-6-luna、埋め込みはローカルの all-minilm を使う。実行先は案件の model_call 監査記録で stage が generation の provider、model、outcome を確認する。DEMO-GPT-1215-A/B/K が確認済みの OpenAI 実行。DEMO-OAI-1215 は版番号照合修正前のローカル実行。

合成20種を公開。SYN-001 と SYN-009 は旧版 1 を保持し、同梱版 1 の内容を 1-eval1215 で再公開した。この2種の再公開版のみ版番号の対応を定義し、定義の他の全項目・添付・検索抜粋の検証を維持する。ワーカーだけをローカル版に戻す場合は受付を一時中断し、待機中・実行中のジョブがなくなってから次の順に切り替える。公開基準は変わらない。

    docker stop policylens-openai-eval-1215-worker-1
    docker start policylens-c2-1215-worker-1

### 通常の Compose 構成

既定は従来の推論処理と SSE 表示。SDK を試す場合は backend の依存関係を pyproject.toml から更新し、API の環境変数 `POLICYLENS_COPILOT_ENGINE=agents_sdk` を設定して再起動する。Compose では通常のデモ環境を準備した上で `POLICYLENS_COPILOT_ENGINE=agents_sdk docker compose up -d --build api frontend` を使う。既存のプロバイダー選択と合成データ制限を維持する。Ollama では /v1/chat/completions のストリーミングとツール呼び出しへの対応が必要。

SDK は質問ごとに許可された読み取り操作を選ぶ。患者情報の取得と回答の確定は既存サービスが行う。SDK の選択は最大1ターン。根拠選択や文章の並べ替えには従来の追加推論があり得る。Queue のページ送りは推論しない。外部モデルでの動作確認には別途費用が発生し得る。

両画面は既存 POST パスに /stream を追加する。started、status、result、done を順次受信し、error または途中切断では回答を履歴に追加しない。本文と引用は再認証後にまとめて返す。Stop で受信を止め、再試行は質問を保持した入力欄から手動で行う。同期処理は実行中の読み取りが戻るまで停止できない場合がある。

切り戻しは API を `POLICYLENS_COPILOT_ENGINE=legacy` で再起動する。JSON 表示に戻す場合は Compose の `POLICYLENS_COPILOT_STREAMING=false` で frontend を再ビルドする。直接ビルド時の変数は `NEXT_PUBLIC_COPILOT_STREAMING=false`。DB移行は不要。

backend で `.venv/bin/python -m pytest -q -k copilot`、frontend で Node 24 を使い `node --test tests/copilot-stream.mjs` と `node tests/copilot-proxy.mjs` を実行する。後者は同じ作業ツリーの Next.js 開発サーバーを止めた状態で実行する。模擬APIが完了する前に最初のイベントが届くことを確認する。

合成デモ専用。実在者の情報を入力しない。OpenAI 設定の画面で質問を送信すると課金される。画面上の回答からは外部送信時のマスキングを確認できないため、個人情報の検査には下記の自動テストを使う。

## 一覧から詳細へ

Nurse でログインし、新しい会話を開く。一覧フィルターを解除して比較する。検索対象は閲覧可能な全案件。結果は時刻とデータによって変わる。

| 順番 | 質問または操作 | 合格条件 |
|---|---|---|
| 1 | Which cases have 6d left before deadline? | 未完了のうち残り表示が 6d の案件だけが出る。0件でもよい |
| 2 | Only Wound Care case | 1の条件を維持して Wound Care だけになる。該当なしなら1で表示されたサービス名に変えて再試行 |
| 3 | How many? | 2の総数と一致する。表示ページ内の件数だけを数えない |
| 4 | Show me the earliest one | 2の中で期限が最も早い案件が出る |
| 5 | How many cases did we receive this week by status? | 今週の全受付に切り替わり、内訳と総数が一致する |
| 6 | Which cases are due within 6 days? | 期限超過を除く今後6日以内。1の表示日数指定と区別する |
| 7 | Show open cases, 2 per page | 3件以上あれば Next page で続きが出る。ボタンでは再推論しない |
| 8 | New conversation を押す | 前の検索と履歴が消える |
| 9 | 分析済み案件を開き What clinical evidence is missing? | 現在の案件に限定される。引用があれば開き、ページと記載を照合する |
| 10 | 別の権限のアカウントに切り替える | 会話を引き継がず、閲覧対象外の案件を返さない |

## 外部送信せずに確認する

backend ディレクトリから実行する。最初のコマンドは合成データとモックで、氏名照合・サービス名保持・DBやNERの障害時にOpenAI呼び出しが0件になることを検査する。

~~~sh
python -m pytest -q tests/privacy/test_db_names.py tests/privacy/test_local_ner.py tests/integrations/test_openai_copilot.py tests/api/test_queue_conversation.py
~~~

次はローカル Ollama に qwen2.5:7b が導入済みで、API環境から接続できる場合に実行する。合成の英語・日本語氏名や医療用語を使い、実モデルの出力を検査する。

~~~sh
LIVE_COPILOT_NER=1 python -m pytest -q tests/privacy/test_local_ner.py
~~~

DB照合は抽出済みの氏名項目に限定される。IDから氏名を復元しない。ローカルNERは確率的な検知であり、未登録の氏名を見逃す可能性がある。検査対象の文字列が1つでも6,000 UTF-8バイトを超える場合や推論結果を検証できない場合は、該当する送信を中止する。
