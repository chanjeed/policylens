# PolicyLens の RAG と動作確認

PolicyLens では、申請を受け付けた後にワーカーが適用方針と診療資料を検索し、その根拠を使って AI が審査基準ごとの判定案を作る。この仕組みを RAG（検索拡張生成）と呼ぶ。**最終判断は医師が記録する。**

- [既存の結果を確認する](#既存の結果を確認する)
- [新しい申請で試す](#新しい申請で試す)
- [検索と判定の仕組み](#検索と判定の仕組み)
- [検索と判定を個別にテストする](#検索と判定を個別にテストする)

## 既存の結果を確認する

ローカルの合成データ専用。実際の患者情報は使わない。未起動の場合は [README の起動手順](../README.md#run-locally)を参照する。

1. [審査画面](http://localhost:3000)を開く。ポートを変更した場合は起動時の設定に合わせる（例 [33127](http://127.0.0.1:33127)）。
2. **Nurse** で解析済みの案件を開き、**History** で解析の完了を確認する。
3. **Policy & evidence** で方針 ID・版と基準ごとの結果を見る。**Evidence · p. 1** などの引用を開き、表示された文がそのページにあり、判定を裏付けているかを確認する。

ここまでの操作で確認できるのは保存済みの結果。API で確認する場合は [API ガイドの Python 例](api-endpoints.md#最初に試す操作)を使う。`GET /api/cases/{case_id}/criteria` の `policy` と各基準の `status`、`citation`（文書 ID・ページ・本文）を画面と照合する。

## 新しい申請で試す

受付からワーカーの処理までを確認する。次の操作ではデモファイルを生成し、申請を登録する。デモの受付番号は固定なので、同じ番号の案件がすでにある場合は重複受付で同じ案件に紐づくことがある。再解析を確認したい場合は下記の個別テストを使う。

1. バックエンドの依存パッケージをインストールした環境で、リポジトリ直下から次を実行する。

   ~~~sh
   python scripts/prepare_demo.py --variant E
   ~~~

2. **Intake** または **Provider** で **New intake → Portal JSON** を選ぶ。`.artifacts/demo/portal.json` を指定し、**Submit request** で送信する。受付番号は `POLICYLENS-DEMO-MRI`。この例では FAX は不要。
3. **Nurse** に切り替えて同じ案件を開く。解析は非同期なので、完了後に再度開き、次の期待値と照合する。

### 腰椎 MRI の期待値

[正解データ](../dataset/synthetic_policies/evaluation/labelled_cases.json)の `CASE-SYN-001-E` は方針 `SYN-001` 第 1 版を使う。以下は Portal JSON に添付された PDF の例。

| 基準 | 期待値 | 確認する根拠 |
|---|---|---|
| SYN-001-C1 | `met` | 1 ページ目の「Requested service: Lumbar MRI.」 |
| SYN-001-C2 | `met` | 1 ページ目に保存療法を 6 週間完了した記述「six completed weeks」がある |
| SYN-001-C3 | `unclear` | 保存療法の要約書が不足しており、正解データの引用は `null` |

治療期間の記載はあっても、必要な要約書が揃っていない。期待される推奨は `pend_for_review`（要審査）。資料の不足だけで `not_met`（明確な不適合）とは判定しない。

**Case copilot** で `What is missing for this lumbar MRI?` と質問し、回答に `conservative care summary` が含まれるかを確認する。質問と回答は履歴に残る。Copilot は保存済みの分析結果を参照するため、この質問で検索やモデル推論は再実行されない。

## 検索と判定の仕組み

1. **資料を読み取る。** [ワーカー](../backend/app/worker.py)が受付後のジョブを処理する。PDF の埋め込みテキストを抽出し、画像ページには [Tesseract OCR](../backend/app/ocr.py) を使う。識別情報をマスクし、文書 ID とページを保持した短い文章に分ける。
2. **適用方針を絞る。** [方針一覧](../dataset/synthetic_policies/policy_manifest.json)をプラン、サービスコード、受付時点の発効日、指定されたサービス種別や方針 ID・版で絞る。候補が一つに決まらなければ人の確認に回す。
3. **基準ごとに検索する。** 方針名・基準文・必要書類名を検索文にする。[検索処理](../backend/app/policy_search.py)は申請資料と方針本文を別々に順位付けする。申請資料から上位 4 件まで、方針からは基準に指定されたページと補足ページの範囲で上位 2 件までを選ぶ。
4. **根拠を選んで判定する。** [解析処理](../backend/app/analysis.py)は基準と番号付きの根拠候補を Ollama の `qwen2.5:7b` に渡し、判定と引用元 ID を構造化して受け取る。代替条件（`any_of`）は各条件の規則を個別に渡して結果を統合する。引用元を候補と照合し、根拠を検証できない場合や未解決の矛盾がある場合は `unclear` とする。
5. **結果を保存する。** [業務処理](../backend/app/workflow.py)が案件の資料の版と判定案を管理する。画面では引用を開き、人が内容を再確認できる。

### キーワードと意味の両方で探す理由

「MRI」のような固有の語はキーワード検索で拾いやすい。一方、同じ治療を異なる表現で記載した文章は、意味の近さも使うと候補に含められる。

| モード | キーワード検索 | 意味検索（Compose 環境） |
|---|---|---|
| `fts` | PostgreSQL の英語全文検索と `ts_rank` | `all-minilm` でベクトル化し、pgvector でコサイン類似度を計算 |
| `bm25` | Python の BM25 で単語の出現頻度・希少性・文書長を考慮 | `fts` と同じ |

各モードではキーワード検索と意味検索の順位を RRF（Reciprocal Rank Fusion）で統合する。各検索でスコアが正の候補に `1 / (60 + 順位)` を加算する。両方で上位の文章ほど選ばれやすい。検索上位に入っただけでは、その基準を満たす証明にはならない。

## 検索と判定を個別にテストする

リポジトリ直下で、起動時と同じ Compose プロジェクトと環境変数を使う。既存 DB のパスワードは再生成しない。次のコマンドでサービスの状態とモデルの有無を確認する。

~~~sh
docker compose ps
docker compose exec -T ollama ollama list
~~~

### 1. 方針の検索だけを確認する

~~~sh
docker compose exec -T api python - < scripts/check_policy_search.py
~~~

[検索テスト](../scripts/check_policy_search.py)は PostgreSQL と実際の埋め込みモデルを使用する。適用外のプランや発効日前の申請を除外できること、各基準の対象ページが検索結果に含まれることを検査する。`top-four hits` は上位 4 件に正解ページが入った件数で、全件が上位 4 件に入ることは合格条件に含まれない。

### 2. 判定と引用まで確認する

~~~sh
docker compose exec -T api python - < scripts/check_review.py
~~~

[判定テスト](../scripts/check_review.py)は腰椎 MRI の A・E・H・D の 4 ケースを直接解析する。各行に基準一致率、正解引用との一致率、処理時間、エラーが出る。終了コード 0 を確認し、失敗時はケース ID ごとに正解データと照合する。受付やキューの動作は画面での新規申請で確認する。

### 3. 検索方式を比較する場合

~~~sh
docker compose exec -T api python -m evals.run_quality --search-mode both --case-limit 1
~~~

[評価ツール](../backend/evals/run_quality.py)で同じ 1 件を両方式で解析する。これは動作確認用。全件比較では `--case-limit 1` を外す。実モデルを繰り返し呼ぶため、他の評価や負荷試験と重ねずに実行する。基準一致率と引用一致率を比較し、処理時間にはモデル推論も含まれる点に注意する。

### 困ったとき

| 症状 | 確認すること |
|---|---|
| 案件が解析待ちのまま | `docker compose ps` で worker と ollama の稼働を確認。モデル一覧に `all-minilm` と `qwen2.5:7b` があるか確認する |
| 解析後も方針が空 | サービスコード、プラン、発効日、指定された版で方針が一つに決まるか確認する |
| 引用がない | まず判定が `unclear` か確認する。必要書類がある場合は、該当ページの読み取り結果と検索候補を調べる |
| Compose で対象が見つからない | `docker compose ls` で起動時のプロジェクト名を確認し、同じ設定のシェルで再実行する |
