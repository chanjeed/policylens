# OpenAI Copilot

## Copilot だけを有効にする

合成データ専用の環境で、承認済みのキーをシークレット管理ツールから `OPENAI_API_KEY` に供給する。キーをコマンドやリポジトリに記載しない。次の設定で API にシークレットと外向き通信を追加する。ワーカーの設定は独立している。

~~~sh
docker compose -f compose.yaml -f ops/openai-copilot.compose.yaml up -d --build --no-deps api
~~~

フロントエンドにも変更を反映する。回答の **AI assisted · OpenAI** で利用先を確認できる。既定のモデルは `gpt-6-luna`。API サービスの `POLICYLENS_COPILOT_PROVIDER=openai` とデモアカウントの有効化が必要。ワーカー用の設定だけでは対話は切り替わらない。

各質問につきツール選択で1回、必要に応じて根拠選択でもう1回の有料リクエストが発生する。送信先は Responses API に固定し、保存設定は `store=false`。自由入力や DB の内容は合成データとみなせるデモ環境に限る。マスキングは完全な匿名化を保証せず、対話ではワーカーの PDF ハッシュ照合は適用されない。実患者の情報を入力しない。症例の埋め込みは引き続き Ollama を利用する。

通信障害や不正な出力では再送せず、質問を保持し、再試行を案内する。ケース一覧では Responses API の function calling でツールを1つ選び、API が検索結果と集計を返す。ページ送りボタンではモデルを呼ばない。通常構成に戻す場合は `docker compose -f compose.yaml up -d --no-deps --force-recreate api` で API を再作成する。

ファイル名や画面上の区分だけでは送信を許可しない。改変ファイルや未確認の版はローカル処理になる。合成データを更新した場合は内容と出所をレビューしてから [照合値](../backend/app/libs/ai/provenance.py) を更新する。
