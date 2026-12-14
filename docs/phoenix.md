# Phoenix で方針抽出・案件分析・検索の失敗を調べる

ワーカーの方針抽出、案件分析、公開後の索引作成と、管理者の方針検索を計測する。キューでの待ち時間は含まない。監査記録は引き続き PolicyLens で管理する。

## ローカルで有効にする

[README の起動手順](../README.md#run-locally)で最新の API イメージをビルドし、モデルと各サービスを準備する。ワーカーもこのイメージを使う。同じシェル、同じ Compose プロジェクトで、実行中のジョブが終わってからリポジトリ直下で操作する。送信先の切り替え時に API とワーカーが再作成され、処理中のリクエストが中断する可能性がある。

1. 初回のみ、外部レジストリからの取得が許可された環境で `docker compose --profile phoenix pull phoenix` を実行する。イメージが手元にあれば省略できる。
2. Phoenix を起動する。ホストの 6006 番が使用中なら、先に `export POLICYLENS_PHOENIX_PORT=16006` を実行し、ブラウザーのポートだけ変更する。

   ```sh
   docker compose --profile phoenix up --no-build --pull never -d phoenix
   ```

3. [Phoenix](http://127.0.0.1:6006) が開いたら、API とワーカーで OTLP/HTTP 送信を有効にする。コンテナ間のポートは常に 6006。通常の起動では送信先が空で、Phoenix を起動しただけでは計測は始まらない。

   ```sh
   export POLICYLENS_PHOENIX_ENDPOINT=http://phoenix:6006/v1/traces
   docker compose up --no-deps --no-build --pull never -d api worker
   ```

Phoenix と API・ワーカーは専用の内部ネットワークで通信する。Phoenix だけが画面公開用ブリッジにも接続し、ホストには HTTP の 1 ポートのみをループバックで公開する。UI と受信口は同じポートを使い、認証を設定していない。信頼できる開発端末で合成データだけを扱い、ポートを転送・共有しない。

## 合成 PDF で確認する

1. [PolicyLens](http://127.0.0.1:3000) で **System Admin → Policy library → Upload policy** を開く。**Source** で **Synthetic** を選び、[合成の腰椎 MRI 方針](../dataset/synthetic_policies/pdf/SYN-001_v1_Lumbar_MRI.pdf) を **Upload PDF** で登録する。検証用 DB に下書きが残る。公開操作は不要。
2. 抽出が終わって数秒後、Phoenix の **Projects → policylens** で最新の `policy.extract` を開く。同時実行時は方針詳細 URL の内部 UUID と `policy_version_id` を照合する。途中で失敗すると、後続の処理が省略されることがある。
3. タイムラインで各工程の所要時間と成否を比較する。例えば `ollama.chat` が複数回あれば、`attempt` ごとの時間と失敗した試行を確認する。子工程が失敗しても PDF 本文を読み取れた場合は下書きが保存される。保存成功だけでは AI 提案の成功を判断できない。

| 工程 | 確認する内容 |
| --- | --- |
| `policy.pdf` | PDF の読み取りと必要な OCR、ページ数と文字数 |
| `policy.select` | モデルに渡すページの選択、選択後の分量 |
| `policy.prepare` | モデルへのリクエストの準備 |
| `ollama.chat` | 試行ごとのモデル応答待ち、取得できた場合のトークン数 |
| `policy.schema` | 応答の構造検証 |
| `policy.verify` | 原文との照合、基準数 |
| `policy.save` | 抽出結果と処理状態の保存 |

## ステップ3の進捗を確認する

**3. Analyze policy and prepare draft** の間は、Phoenix の **Spans** で `policy.progress` を検索する。親の `policy.extract` と各試行の `ollama.chat` は終了後に届く。処理中は一覧を更新し、最新の `policy.progress` の属性を見る。バッチ送信で数秒遅れる場合がある。

- 各試行の開始時と約15秒ごとに記録する。`policy_version_id` で対象を照合する。
- `attempt=1` は初回（analyzing）、`attempt=2` は再試行（retrying）。`elapsed_seconds` はその試行の経過秒数で、再試行時に0に戻る。
- 進捗スパンの OK は観測が完了したことを示す。生成の完了率や残り時間は取得できない。最終結果は `policy.extract` で確認する。

## 遅延と失敗の見分け方

公開資料・CMS・長い合成資料は原文候補をバッチごとに分類する。各バッチの出力上限は320トークン。失敗や予算超過がある場合は `policy.verify` の `unclassified_count` と `skipped_batches` を確認する。親が OK でも未分類の候補が残ることがある。

短い合成資料の出力上限は2,560トークン。`done_reason` が `length` で `policy.schema` が失敗した場合は、JSON の途中で生成が打ち切られた可能性がある。

- **モデルの応答が遅い場合**は、`ollama.chat` の `load_duration`（モデル読み込み）、`prompt_eval_duration`（入力処理）、`eval_duration`（出力生成）を比較する。単位はナノ秒で、10 億で割ると秒になる。入力と出力のトークン数はそれぞれ `prompt_eval_count` と `eval_count`。
- **約 20 分待って提案が出ない場合**は、同じトレースの `attempt=1` と `attempt=2` を確認する。方針抽出の応答待ちは各 600 秒で、処理権の有効期間は 25 分。親の `error_code` が `suggestions_timeout` なら両方がタイムアウトした。応答の統計は残らない。PDF 本文があれば `policy.save` の `status` は `draft` になる。
- **モデルが応答しても提案が出ない場合**は、`policy.schema` と `policy.verify` のどちらで失敗したかを確認する。前者は応答形式、後者は原文との照合を調べる手がかりになる。

属性には方針版の内部 UUID、リビジョン、モデル名、件数、処理時間、状態やエラー種別などを使う。ファイル名、PDF 本文、プロンプト、モデルの回答本文、例外メッセージ、患者や案件の識別子が含まれないことを確認する。

## 案件分析・検索の見方

合成案件を登録すると、ワーカーが引き受けた処理ごとに `case.analysis` が作られる。ジョブの再実行は別のトレースになる。案件の識別子は送らないため、検証時は処理時刻を照合する。管理者が方針詳細で **Test search** を実行すると、API 側の `rag.search` が作られる。

| 工程 | 確認する内容 |
| --- | --- |
| `case.run` | 文書読み取りの `case.documents`、検索、判定の `case.assess`、検証の `case.validate`。対象の方針や資料がない場合は途中で終了する |
| `case.save` | 保存処理とトランザクション。最終的な案件状態は PolicyLens の監査で確認する |
| `rag.retrieve` | 証拠の検索件数と方針の検索経路。保存済み索引は indexed、都度検索は on_demand、証拠なしは no_evidence |
| `rag.index` | 索引ジョブ取得後の処理。ready は作成完了、retrying は再試行待ち。ジョブ取得前のモデル設定エラーはワーカーのログで確認する |
| `rag.search` | indexed と on_demand に加え、長文のキーワード検索は keyword、ハイブリッド検索の障害で代替検索に切り替えた場合は fallback |
| `rag.lookup` | hit は索引が利用可能だったことを示す。検索結果が 0 件でも hit になり得る |
| `rag.rank` / `rag.rerank` | 候補の順位付けと、設定時のみ実行する再順位付け |
| `embedding.batch` | 入力件数と所要時間。Ollama の場合は `ollama.embed` で各試行を確認する。長文を分割して再処理すると fallback が付く |

再試行で回復すると、最初の試行が ERROR でも親は OK になる。検索語、案件 ID、ベクトル、判定内容は記録しない。

## Ollama の CPU・メモリと推論速度を照合する

応答が返った `ollama.chat` では、入力処理速度が `prompt_tokens_per_second`、出力生成速度が `output_tokens_per_second` に表示される。どちらも該当工程のトークン数をその工程の秒数で割った値で、モデルの読み込み時間は含まない。タイムアウトや統計の欠落時は速度を表示しない。

タイムアウト中の負荷を見るには、抽出を開始する前に別のターミナルで次を実行する。ホストの Docker CLI と、backend の依存関係を導入済みの Python 3.12 以上が必要。リポジトリ直下から実行し、コンテナ名は対象プロジェクトのものに、ポートは Phoenix のホスト側ポートに合わせる。

```sh
docker ps --format '{{.Names}}' | grep 'ollama-1$'
cd backend
POLICYLENS_PHOENIX_ENDPOINT=http://127.0.0.1:6006/v1/traces \
  .venv/bin/python -m app.observability.resource_monitor --container policylens-ollama-1 --interval 5
```

標準出力に数値が出たら抽出を開始する。1 回だけ確認する場合は `--once` を付ける。連続計測は Ctrl+C で停止する。送信先が未設定なら標準出力のみ。ローカルの Unix ソケットを使い、対象は `policylens-ollama-1` または `policylens-*-ollama-1` に限る。Docker の取得失敗時には警告を出し、その回の記録を省く。

Phoenix の **Spans** で推論と同時刻の `ollama.resources` を確認する。各観測は独立したトレースで、特定のリクエストとの紐付けはない。コンテナ名は送信しないので、同じ Phoenix に対しては一度に 1 コンテナを計測する。

- `cpu_percent` は論理 CPU 1 個分が 100%。複数コアで 100% を超える。
- `memory_bytes` と `memory_limit_bytes` は Docker の丸め済み表示から換算した概算値。`memory_percent` は Docker が表示した使用率。Docker Desktop の上限は仮想マシンの容量を反映する場合がある。
- 短い負荷のピークは観測間隔の間に発生することがある。CPU 使用率やメモリ使用率だけで遅延原因を断定せず、他の処理との重なりやモデルの読み込み時間も確認する。

## 停止と切り戻し

Phoenix の作業領域は 128 MiB の一時ストレージ。**Phoenix の停止でトレースが消える**。必要な確認を済ませてから停止する。停止中の動作を確かめる場合は、次の 1 行だけを先に実行し、[別の合成方針](../dataset/synthetic_policies/pdf/SYN-002_v1_Cataract_Extraction.pdf) を登録する。送信できなくても、PolicyLens 側で抽出結果を確認できることを確かめる。

```sh
docker compose --profile phoenix stop phoenix
```

ジョブとリクエストの終了後、送信先を解除して API とワーカーを通常構成に戻す。Phoenix の停止だけでは送信設定が残る。

```sh
unset POLICYLENS_PHOENIX_ENDPOINT
docker compose up --no-deps --no-build --pull never -d api worker
```
