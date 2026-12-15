# 合成データでの OpenAI API 利用

通常の Compose は Ollama を使う。専用設定を追加すると、ワーカーは次の入力に限り OpenAI Responses API を優先する。API の利用には費用がかかる。実患者データを扱う環境ではこの設定を使わない。

| 処理 | 外部送信できる範囲 |
|---|---|
| 案件の基準照合と診療要約の根拠選択 | 添付がすべて同梱の合成案件 PDF と一致し、審査基準と検索結果も同梱版に一致する場合のマスク済み抜粋 |
| 保険ポリシーの抽出 | ハッシュを確認した合成 PDF と公開 CMS LCD のマスク済みテキスト |
| OCR、埋め込み、DB 検索、追加資料依頼の下書き | 常にローカル |
| Copilot の対話 | 下記の専用設定を有効にした合成デモでのみ、マスク済みの質問、直前の文脈、集計や根拠の抜粋を送る |

## Copilot だけを有効にする

合成データ専用の環境で、承認済みのキーをシークレット管理ツールから `OPENAI_API_KEY` に供給する。キーをコマンドやリポジトリに記載しない。次の設定で API にシークレットと外向き通信を追加する。ワーカーの設定は独立している。

~~~sh
docker compose -f compose.yaml -f ops/openai-copilot.compose.yaml up -d --build --no-deps api
~~~

フロントエンドにも変更を反映する。回答の **AI assisted · OpenAI** で利用先を確認できる。既定のモデルは `gpt-6-luna`。API サービスの `POLICYLENS_COPILOT_PROVIDER=openai` とデモアカウントの有効化が必要。ワーカー用の設定だけでは対話は切り替わらない。

各質問につきツール選択で1回、必要に応じて根拠選択でもう1回の有料リクエストが発生する。送信先は Responses API に固定し、保存設定は `store=false`。自由入力や DB の内容は合成データとみなせるデモ環境に限る。マスキングは完全な匿名化を保証せず、対話ではワーカーの PDF ハッシュ照合は適用されない。実患者の情報を入力しない。症例の埋め込みは引き続き Ollama を利用する。

通信障害や不正な出力では再送せず、質問を保持し、再試行を案内する。ケース一覧では Responses API の function calling でツールを1つ選び、API が検索結果と集計を返す。ページ送りボタンではモデルを呼ばない。通常構成に戻す場合は `docker compose -f compose.yaml up -d --no-deps --force-recreate api` で API を再作成する。

ファイル名や画面上の区分だけでは送信を許可しない。改変ファイルや未確認の版はローカル処理になる。合成データを更新した場合は内容と出所をレビューしてから [照合値](../backend/app/libs/ai/provenance.py) を更新する。

## ワーカーの有効化

[通常の手順](../README.md#run-locally) で変更を含むイメージをビルドし、両方のローカルモデルとデータベースを準備する。合成データ専用の環境でキューが空であることを確認する。起動時点で待機中の対象ジョブにも課金が発生し得る。

組織で承認されたキーをシークレット管理ツールからシェル環境変数 `OPENAI_API_KEY` に供給する。Compose はワーカーだけにシークレットをマウントする。キーをリポジトリやコマンド履歴に書かない。専用ネットワークはワーカーに外向き通信を許可する。ネットワークの送信先制限は別途必要になる。

ワーカーと Copilot は既定で `https://api.openai.com/v1` に接続する。承認済みの Gateway に切り替える場合は、起動前に `export POLICYLENS_OPENAI_BASE_URL=https://gateway.example/team/v1` の例を実際の HTTPS URL に置き換えて設定し、対象コンテナを再作成する。`/responses` は自動で付く。空値、認証情報、クエリ、フラグメントは指定できない。指定先には Bearer キーと入力が送信されるため、専用キーと保存方針を確認する。Responses API の Structured Outputs と Copilot のストリーミング・関数呼び出しへの対応が必要。戻す場合は変数を unset し、キーを元に戻して再作成する。

~~~sh
docker compose -f compose.yaml -f ops/openai-demo.compose.yaml up --no-build --pull never --no-deps -d worker
~~~

既定モデルは `gpt-6-luna`。このモデルに限り `reasoning.effort` を `low` に設定する。変更する場合は起動前に `POLICYLENS_OPENAI_MODEL` に Structured Outputs 対応モデルを指定し、単価も見直す。Web 検索と外部ツールは使わず、`store=false` を指定する。これは保持ゼロや BAA 適用を保証しない。実運用には契約、対象組織と保持設定、権限、監査の別途審査が必要。[対象機能一覧](https://help.openai.com/articles/20001069)

## 費用と比較評価

起動前に契約単価を USD / 100万トークンで設定すると、監査イベントの `estimated_cost_nano_usd` に推定額が残る。10億で割ると USD に換算できる。

- `POLICYLENS_OPENAI_INPUT_USD_PER_MILLION`
- `POLICYLENS_OPENAI_OUTPUT_USD_PER_MILLION`
- `POLICYLENS_OPENAI_CACHED_INPUT_USD_PER_MILLION` は省略時に通常の入力単価を使う。

単価や使用量が取得できない場合、費用は不明として扱う。まず同じワーカーで合成案件を1件ずつ比較する。2行目は有料の API を呼び出す。

~~~sh
docker compose exec -T -e POLICYLENS_GENERATION_PROVIDER=ollama worker python -m evals.run_quality --case-limit 1
docker compose exec -T worker python -m evals.run_quality --case-limit 1
~~~

`runs[].generation.models` で実際の呼び出し先と成功数を確認する。予算承認後に両方の `--case-limit 1` を外すと同じ200件を比較できる。エラー、`fallback_cases`、`local_only_cases` を区別し、混在結果を単一モデルの精度として報告しない。

## 障害と切り戻し

通信障害、HTTP 408・429・5xx の場合は Ollama に切り替える。認証エラー、拒否、形式不正では代替生成を行わない。既存のジョブ再実行では再び API を呼ぶ可能性がある。監査イベントで試行ごとのモデルと結果を確認する。最終判断は引き続き人が行う。

処理中のジョブ終了後に、通常の構成でワーカーを再作成する。

~~~sh
docker compose -f compose.yaml up --no-build --pull never --no-deps -d --force-recreate worker
unset OPENAI_API_KEY
~~~
