# PolicyLens の実装

## 実行計画　配布資料の整理

対象は通常の利用案内、段階導入の採算、リリース判定と評価証跡（1〜3）。実演台本・起動試験は対象外。DB接続、課金、公開はしない。旧ZIPと作業素材は保存する。

- [x] READMEの個人環境依存を解消。旧操作と参照されない素材は梱包時のみ除外する。
- [x] 発表資料12・17・19ページと事業資料・計算機の整合性とリンクを検証する。
- [x] 現行判定と過去の証跡を区別し、ZIP展開後の参照・内容・機密検査を確認する。

旧ZIPと同じアプリ入力を保持し、独立した新規ZIPで確認する。失敗時も既存アーカイブは置換しない。

### Review

PolicyLens-20261221-reviewed.zip は963ファイル。旧版から35ファイルを除外し、台本・実演ガイド・マニュアル・アプリ入力の一致を確認。ROIはオフラインで初期値7.6%、追加1分で0.2%、比率合計エラーと復帰を確認。ローカルリンクのファイル存在確認、ZIP整合性、回帰230件、VEX照合13件が成功。Banditと設定済Gitleaksは0件。既存DB接続、アプリ起動、有償評価は実施せず。

## 実行計画　アプリイメージの最小権限化

目的と制約。既存DB・有償評価・公開には触れず、既知のHIGH 11行の成立条件を削減する。旧記録は維持し、再ビルドした組だけを評価する。

- [x] 依存調査。mount単体は削除可能。libacl1はcoreutilsなどとOCRに必要。
- [x] Dockerfileでmountと特権ビットを削減し、Composeでアプリの権限取得を禁止する。
- [x] 専用タグでビルド。固定DBのTrivy、VEX照合、非root・権限・FAX・OCRと展開テストで判定する。
- [x] Reviewに実測と残件を記録し、証跡とZIPを更新する。

### Review

internal/evidence/runtime-hardening.md に記録。生の検出99→95、保留11行のうち1行は削除で解消し、10行は対象構成で影響なし。VEX後0。OCR 18/18、隔離テスト47件、画面200、FAX模擬受付とroot拒否を確認。PolicyLens-20261220-hardened.zip 展開後に入力一致、回帰230件、VEX 13件、Bandit・設定済Gitleaks検出0を確認。既存DB・有償評価・昇格は未実施。

判断と再実行。両Dockerfileとcompose.yamlを変更し、ops/check_vex.pyでイメージIDと構成を照合する。根拠が不足する行は保留。別タグ、別の一時領域で繰り返し、失敗時は旧イメージとZIPを保持する。判定の根拠と手順はinternal/evidence/security-recheck.mdを参照。

## 依頼内容・期間条件の判定

- [x] 隔離環境で修正前のモデル判定と検証理由を取得。依頼の否定と期間の過大評価を確認。
- [x] 案件IDや正解を参照せず、依頼欄と期間条件の入力を改善する。引用・矛盾・不明の検証は維持する。
- [x] 回帰テストと隔離したPostgreSQL、Qwen 2.5 7B、MedCPTによる18件の再評価で、推奨・各基準・引用を照合する。

### Review

回帰テスト232件合格。既存DBに接続せず一時環境で18件が初回完了。生成監査17件、添付なし1件、固定結果0件、承認推奨9件、保留9件。1047の依頼はモデルが充足と判定。1058は期間不足をモデルが認識し、例外条件の誤判定を引用の明示的な否定で訂正。ほか16件の推奨と基準判定は変化なし。ラベル付き13件で推奨13/13、基準39/39、指定引用を含むもの37/37。残り5件は資料と照合。検証コンテナ停止済み。

## 審査結果の出所と評価資料

既存DBやデータは変更しない。backend/app/presenters/review.py で文書版と生成監査を突き合わせ、frontend/components/organisms/case-detail.tsx で由来を表示する。固定結果・生成記録あり・呼び出しなし・不明の4区分を使い、判別できない場合は推測しない。権限のない利用者には項目を返さない。

- [x] 隔離テストで出所の判定、別文書版・権限の境界を確認する。
- [x] モックAPIとブラウザで出所の切替・画面幅・旧API互換を検証する。
- [x] READMEから専用の準備手順を外し、デモ解説・評価証跡へのリンクと数値を確認する。
- [x] 仕様更新により、1042・1043を含む全件を通常受付に変更し、固定分析生成は自動テストに限定する。

### Review

一時PostgreSQL 16で18件すべて受付済み、ジョブ18件、分析結果と署名各0件、患者18人、履歴20件、添付17件を確認。再実行時の件数は不変。過去の固定2件・ジョブ16件の記録は変更前の結果。バックエンド212件合格、ローカルOllama依存1件スキップ。型検査、Playwrightのpolicy-changeとcase-policy、相対リンクと差分の確認に合格。既存DB、モデル実行、配布用PDF・動画は対象外。

## 提出用PostgreSQLの初期データ

- [x] 通常の起動・既存のDB設定を維持し、新規展開先だけで使う `make submission-demo` をREADMEとMakefileに追加。既存ホストの設定は接続前に拒否する。
- [x] scripts/submission_demo.py で空のDBを確認し、ポリシーと患者・案件を同一取引で投入する。既存データがあれば中止し、再試行は空の環境で行う。
- [x] 外部通信なしの一時PostgreSQLでマイグレーション後、18件、18人、履歴20件と再実行拒否を確認。既存のDB・ボリュームは使わない。

### Review

外部通信を遮断した一時Compose環境でpgvector PostgreSQL 16にAlembicを適用。API起動後の `make submission-demo` で案件18件・患者18人・受付前の審査履歴20件・公開ポリシー20件・ジョブ16件・異なる添付17件を確認した。再実行は拒否され、集計値は変化なし。既存環境では接続前に拒否。関連テスト28件成功。モデル実行、画面操作、イメージの新規ビルドは対象外。前回のSQLiteは提出に使用しない。

## 提出用デモの選別

- [x] 既存DBを変更せず、空の提出用DBだけに合成18件を生成する。
- [x] 全件の患者情報、受付前の審査履歴、添付重複、採番、既存DBへの投入拒否を確認する。

### Review

隔離したSQLiteで18人、受付前の履歴20件、添付17件（重複なし）を確認。整合性検査と外部キー検査に合格。看護師向けAPIで全件の患者情報を確認し、関連テスト27件成功。1042と1043は固定の分析例。外部モデルは呼び出さず、16件はジョブ待機中。提出用PostgreSQLとブラウザでの確認は未実施。

## デモ反映と実モデルでの照合

- [x] 既存50件を保持し、デモのAPI・ワーカー・画面に review-reuse-1220-r3 を適用。旧タグ medcpt-local を保持。
- [x] 合成案件 PA-0001117 で審査1件と承認されたCopilot計6問を実行。承認・却下の署名は行わない。
- [x] 適用ポリシー原文の検索を判定一覧から分離し、同一ページ前後の候補を含める。

### Review

審査とCopilotの監査記録はすべてOpenAI gpt-6-luna。1問目はストリーム取得に失敗し監査のみ確認。2～3問目の画面ではMRI依頼、保存療法5週間、例外不該当、要約書なしを確認。4問目は判定一覧のみ、5問目は例外条文の検索漏れがあった。修正後の6問目で適用版5ページの条文が一致した。画面記録は .artifacts/browser/real-rag-1220-*.png に保存。オフラインの全体テスト860件合格、OllamaとDeepEvalに依存する5件スキップ。

## 審査と案件Copilotの根拠を一致させる

```md
# 保存済みの審査を使う

## Progress

- [x] 判定・引用を優先し、廃止後も適用された版だけを参照する。
- [x] 文書更新・再審査の前後で旧回答を拒否する。
- [x] 検索候補を識別し、保存済みの根拠で不足する場合だけ追加検索する。
- [x] 整合性テストとChromiumで結果と引用を照合する。

## Plan and decisions

backend/app/services/analysis/pipeline.py でマスク済みページ内の候補を識別し、同じ解析結果から案件Copilotが復元する。検索候補は判定として扱わない。backend/app/workflows/copilot.py で保存済みの判定・候補を先に使い、不足時は追加検索する。画面から文書版を送りAPIの開始時と終了時に確認する。既存データの書き換えや新規依存は不要。

## Validation and recovery

backend の pytest、frontend の型検査とビルド、ローカルの合成案件で引用、検索回数、ポリシーの版、更新後の挙動を照合する。検証は独立DBで繰り返し、既存DBには書き込まない。

## Review

検索時の文書IDとページだけでは同一ページ内の候補を区別できないため、解析結果内の候補キーを追加。ページ保存上限を超えて復元できない候補はマスク済み抜粋を一度だけ保存する。以前の解析では判定と引用を使い、識別できない検索候補は復元しない。

OCR入りのオフラインコンテナでpytest 857件合格。Ollama 1件とDeepEval 4件はスキップ。保存済みの根拠で回答できる場合は追加検索0回、不足時は1回を確認。frontend の型検査、本番ビルド、ストリームテスト、review-assistance、policy-changeが合格。

Chromiumと実API、合成PDF、メモリDB、固定のモデル応答で引用文・ページの一致、廃止版の参照、再審査時の回答クリアを確認。2タブで文書を追加し、旧版の質問への409と新版への自動更新を確認。実モデルの精度・所要時間、PostgreSQL、Bruno CLIは未検証。
```

## 提出前の機能整合性

```md
# 審査画面とサーバーで同じ判断条件を使う

## Progress

- [x] 同じ文書版への二重署名を防ぎ、二人目に初回結果を表示する。理由は推奨承認時のみ任意、入力時は8〜3000文字とする。
- [x] 一覧とCopilotで未確認FAXを通常案件から分け、一覧のリンクと詳細タブを一致させる。
- [x] 派生ポリシーの出典を固定し、保存時にも検証する。
- [x] APIテストとChromiumで5件を確認する。

## Context and plan

backend/app の案件表示と一覧APIで署名状態と遷移先を返し、frontend の審査画面で利用する。Copilotの集計にも一覧の判定を使う。派生版は元の出典を維持する。新規依存・DB変更なし。

## Validation and recovery

backend で .venv/bin/python -m pytest、frontend で pnpm typecheck と tests 配下のPlaywrightを実行し、上記の表示と送信可否を確認する。既存DBを変更せず独立した合成データで再試行する。

## Review

既存のOCR入りDockerイメージでネットワークを無効化し、SQLiteでpytestを実行。846件合格、OllamaとDeepEvalに依存する5件はスキップ。ホストのOCRツール不足とガイドのリンクずれを切り分け、リンクを修正した。pnpm typecheck、pnpm build、git diff --check 合格。

ChromiumとローカルAPIで通常2件・未確認1件、解析失敗と臨床審査の遷移、短い理由の拒否、推奨承認での理由省略、署名者の待機と別医師の確定、公開分類の派生版の保存と再読込を確認。単一接続のメモリDBは直列で使用し、質問の検索条件と追加情報回答後の解析結果にはテスト値を使用した。frontend/tests の feedback、queue-actions、policy-versions、draft-protection、policy-change、information-requests も合格。Bruno CLIは未導入。
```

## モバイル・アクセシビリティ改善 7〜8

- [x] 審査一覧を省スペース化し、幅390pxで先頭案件を350px以内に表示する。検索・絞り込み・並べ替えを維持する。
- [x] 詳細のタブと判定欄への移動を改善し、Copilotの開閉で本文を動かさない。判定権限と確認操作を維持する。
- [x] キーボード、フォーカス、読み上げ用ラベル、入力エラー、タッチ領域とコントラストをPlaywrightで確認する。

frontend の既存コンポーネントとCSSを変更し、モックの回帰テスト・型検査・本番ビルドで検証。依存追加・API変更なし。

### Review

make test-frontend と Playwright の queue-actions、case-policy、nurse-approval、feedback、review-assistance、draft-protection、case-assignment が成功。幅390pxで先頭行の上端347px。幅320、390、1366pxの合成案件の一覧と詳細で測定した文字の最低コントラストは5.62対1。実機、読み上げソフト、全画面のWCAG適合性は未検証。

## Copilot 右下配置

- [x] PCはラベル付き、スマホはアイコンで右下に固定し、本文とチャットの表示範囲を分ける。
- [x] 開閉時の重なり、スクロール位置の復元、質問入力と引用遷移をモックで確認し、型検査とビルドを行う。

### Review

幅1200pxでチャット展開時に一覧が31pxはみ出したため、一覧の実幅でレイアウトを切り替えた。幅320〜1366pxの9条件を含む queue-actions、review-assistance、case-policy、draft-protection、pnpm typecheck、pnpm build が成功。端末のソフトウェアキーボードは未検証。

## 審査画面の改善 4〜6 · 2026-12-18

- [x] 一覧と詳細で残り時間と超過時間を共通表示し、24時間の境界を検証する。
- [x] 推奨と確定の色、主要操作とフィルター、取り下げと否認の確認ボタンを区別する。
- [x] Copilot の入口と質問候補を整理し、自動送信せず編集できることを確認する。

frontend 内で完結し、権限・送信先・判定を維持。型検査、時刻境界テスト、ローカルのモックブラウザテストで確認する。

### Review

pnpm typecheck、pnpm build、deadline-display と copilot-stream の単体テスト、review-assistance、draft-protection、case-withdrawal、patient-context、queue-actions、case-policy、case-assignment が成功。再取得直後の超過時間が古い問題を修正し再検証した。幅320、390、1101、1366pxで一覧と詳細のCopilot開閉を確認。実API・実モデルへの送信なし。

## 審査画面の改善 · 2026-12-18

- [x] 案件詳細の上部を圧縮し、臨床要約と審査操作を確認しやすくする。
- [x] 判定済みの基準を集計し、要確認が1件なら利用可能な理由と出典を直接表示する。
- [x] 一覧の表示密度を変更可能にし、PCとスマホの表示、型検査、モックの審査導線を検証する。

既存の判定・権限とAPIを維持する。frontend の components/organisms を変更し、ローカル開発サーバーで合成データを使う。

### Review

frontend で pnpm typecheck、Playwright の tests/queue-actions.mjs、tests/case-policy.mjs、tests/case-assignment.mjs が成功。モックのアカウント一覧と表示密度変更の待機を補った。幅320、390、1101、1366pxでページの横溢れなし。幅1366pxで先頭行の上端273px、詳細本文311px。実APIでの審査は未実施。

## Copilot search_evidence · 2026-12-18

- [x] Reuse configured retrieval encoders and optional MedCPT reranking on masked passages. Keep two results per source group and verify legacy behavior.
- [x] Compare retrieval, verified page citations, abstention and timed tool stages on the same synthetic packets. Cap external selection at 72 attempts and USD 0.10. Keep case DB and worker unchanged.
- [x] Run isolated regression tests and record results, limitations and rollback.

### Review

842 passed, 6 skipped in the isolated full suite with current scripts and linked guides. See backend/evals/copilot-search-20261218.md for the precision regression and latency scope. The API-only update initially failed because the host model path resolved to the container path. Restored the host path to .artifacts/retrieval-models, verified local HTTP 200 on API, web and proxy, and checked MRI top-1. Rollback uses policylens-api:409efe4-eval for the API alone with the same Compose overlays and host path.

## MedCPT Core · 通常履歴への移行

- [x] 現行の合成Coreを上限0.34 USDで一回評価し、全200件の判定履歴を含む .artifacts/medcpt-history-20261217/core.json を保存。
- [x] 既存import_qualityで登録し、DBの件数・指標・内訳を照合してから固定表示のみ撤去。既存履歴は維持。
- [x] 画面の型・ビルド・履歴操作を検証し、正式版のPPTX・PDF・原稿と評価結果を照合。

### Review

20517ea6-f653-473c-b4da-b51c9557544d はゲート通過。予約額0.3136729 USD、推定利用額0.01332409 USD。DB履歴2→3件。型検査、Nextビルド、Operations画面テスト、DB集計を使った履歴切替・4指標・各20行の内訳表示を確認。ブラウザでは認証・APIをモック、実APIのhealthは200。PDFの10・14ページを目視確認。

## AI Quality · 17 Dec Core

- [x] 保存済みの合成200件の集計を Evaluation history から選択できるようにした。DB履歴・ゲート・比較と分離し、通常履歴との切替と集計IDのAPI送信がないことを反映前後のブラウザテストで確認した。

### Review

原本と表示用の12項目が一致。型検査、Next.js・Dockerビルド、OperationsのモックAPIブラウザテストが成功。フロントだけ更新し、localhost:3000で同テスト成功、実APIのhealthは200。実アカウントのログインは未検証。再評価・DB登録なし。

## Edit as new version

- [x] 公開版をロックして権限・状態・revisionを確認し、PDF・ページ・定義を新しいDraftに複製する。適用日は未設定にして監査を残す。
- [x] 詳細から直接編集に進み、保存・差分・公開と旧版保持をAPIテストとブラウザで検証する。

### Review

バックエンド全体は840件成功、6件スキップ。複製後の再抽出がなく、修正版の公開後も元の版が変わらないことを確認。型検査・ビルド、モックAPIを使ったChromiumの複製・編集・差分表示が成功。実APIとの画面結合、Bruno CLI未導入のためBruno実行、PostgreSQLでの同時操作は未検証。

## Policy の新版登録

- [x] 目的と設計。管理者が公開済み・廃止済みの版から新PDFを登録し、既存版を維持する。作成元IDをDraftに保持し、抽出後もPlan ID・Policy IDと変更可能な版番号を維持する。
- [x] 詳細画面に版一覧と保存済みの内容比較を表示し、既存の確認・公開手順に接続する。
- [x] 権限・採番・再抽出・重複・公開をpytest、画面を型検査・ビルド・Chromiumで検証する。

### Review

OCR入りの隔離コンテナで839件成功、6件スキップ。型検査・ビルド・Chromiumの新版登録と既存のDraft編集・公開シナリオが成功。既存テストのCopilotモックを現行のストリーミング形式に更新した。ブラウザはモックAPIを使用。実APIとの画面結合、Bruno、PostgreSQLでの同時採番は未検証。

## Policy 版の削除

- [x] System Admin が詳細で確認後、pending / draft / failed / 未参照 retired の対象版だけを削除できる。
- [x] 版をロックして全分析履歴を照合し、索引削除と監査を同時に確定する。分析保存側でも版の存在を確認する。
- [x] pytest、型検査、ビルドで権限・状態・履歴保持・画面連携を検証する。

### Review

ローカル pytest は834件成功、5件スキップ、Tesseract 未導入でFAX関連3件失敗。OCR入りの隔離コンテナで失敗分を含む36件が成功。型検査、ビルド、Chromium（モックAPIでキャンセル・確定・一覧遷移）成功。実APIとのブラウザ結合、Bruno、PostgreSQLでの同時実行は未検証。

## デモ先頭10件
- [x] 通常一覧を番号昇順にして、Inbox・明示ソートを維持。ページ単位で検証。
- [x] 固定4件と3経路の6シナリオを再現。初回の既存MRI移行のみバックアップと状態照合を行う。
- [x] OCRと再投入防止をテストし、実DBで6件の処理、他38件の維持、画面の順序を確認。

### Review
実画面で1042〜1051の昇順を確認。合成FAX2件のOCR、添付なしFHIRのモデル呼び出し0件、他5件のOpenAI監査記録を確認。1050は測定値を追記して再分析しReady。後続38件の番号とIDは一致。再実行時は44ジョブ完了、追加0件。既存ガイドのリンク修正後、バックエンド836件成功、6件スキップ。

## 膝下への放散痛の判定

- [x] PA-0001062・PA-0001097のマスキング後の入力を監査ハッシュと照合し、後処理で判定が変わらないことを確認した。
- [x] 痛みの到達点・陰性・情報不足を区別する指示を検証し、対象2件だけを再分析した。

### Review

Dockerで827件成功、6件スキップ。再分析前後とも2件の入力を再構成し、監査記録のハッシュと照合した。PA-0001062はC2がmetとなりReady。PA-0001097は足首までの痛みの記載を引用したが、モデルのC2判定はunclearのまま。両件とも引用検証による判定の変更はなかった。承認想定24件中23件がReady。新しいプロンプトで外部推論を行ったのは2件のみ。

## 合成PDFの否定表現と臨床基準の判定

- [x] 注意書きの誤検出を修正し、実際の否定や閾値不足が保留されることを確認した。
- [x] C2の指示を改善し、旧結果を保持して指定の合成13件だけを再分析した。

### Review

受付IDがPDF記載のIDと異なる場合に5件で誤検出を再現し、修正後の回帰テストで解消。Dockerで826件成功、6件スキップ。合成250件は正解ラベルを使ったオフライン検証。実際のOpenAI再分析は対象13件に限定し、11件がReadyに変わった。PA-0001062とPA-0001097は膝より下への放散痛を示す箇所を引用したがC2がunclearのまま。全40件の最新状態はReady 22件、要確認18件。

## 一覧と評価履歴のページ分け

- [x] [実施計画](pagination.md) に従い、案件・評価履歴の API と共通ページ操作を実装する。
- [x] 全件に対する検索・並べ替え、権限、詳細からの復帰、更新時の選択維持を検証する。

### Review

2026-12-17 Docker のバックエンド全体は820件成功、6件スキップ。型検査、本番ビルド、Playwright 4本が成功。Bruno CLI 未導入のため Bruno は未実行。

## OpenAIの文書処理

### Progress

- [x] 2026-12-17 症例審査、ポリシー抽出、ローカル専用機能、評価の経路を確認した。
- [x] 合成専用デモで送信先のPDF照合を廃止し、マスキングと失敗時の送信停止を検証した。
- [x] 合成EDGE01の5件を再分析し、最新の監査イベントと旧結果を照合した。

### Plan of Work

backend/app/services/analysis と services/policies から用途を明示し、backend/app/libs/ai/model_client.py でマスキング後に設定済みプロバイダーへ渡す。backend で .venv/bin/python -m pytest tests/integrations/test_demo_routing.py tests/privacy を実行する。稼働Workerで5件だけ新しい分析版を作り、同じ案件のOpenAI処理を繰り返さない。旧分析を保持し、外部送信停止にはローカル設定で再起動する。

### Surprises & Discoveries

共通クライアントは下書き作成とCopilotのフォールバックにも使われる。

### Decision Log

2026-12-17 送信範囲を症例審査・ポリシー抽出に限定し、独立した評価データの整合性検査を維持する。

### Outcomes & Retrospective

### Review

合成5件の個別検証後にOpenAIで再分析し、40件の最新結果がOpenAIであることを確認した。追加承認後、デモアカウントとOpenAI設定の両方が有効なWorkerでPDF照合に依存しない処理へ移行。再起動後にモックで審査とポリシー抽出のマスキングを確認した。テスト用コンテナに参照先の運用文書を読み取り専用で渡し、820件成功、6件スキップ。

## OpenAI 起動時の DeepEval

- [x] OpenAI 起動時に評価用 API をビルドし、評価開始時の確認を維持する。
- [x] 起動モードの分岐と稼働 API の準備状態を確認する。

### Review

起動の4通り、評価環境の pip check、isolated_scorer_readiness、git diff --check が成功。再作成した API は Healthy で、判定は gpt-6-luna、ブロック理由なし。有料評価と外部モデルへの接続確認は未実施。

## 40件のデモ構成更新

### Progress

- [x] 2026-12-17 合成PDFの期待値と旧3件の保存済みC2引用を確認した。
- [x] 自動テストで承認想定24件、残り16件、診断コード不足4件と再実行を確認した。
- [x] ローカルDBをバックアップし、14件の入れ替えと3件の再分析を実行して最新結果を集計した。

### Surprises & Discoveries

通常の11ポリシーには承認想定が19件ある。追加5件は既存のEDGE（境界条件用の合成PDF）を使い、外部送信せずに処理できる。

### Decision Log

2026-12-17 既存の審査基準を維持し、期待ラベルはテストでのみ照合する。C2（2番目の条件）の調査3件は旧結果を残すため新しい版で再分析する。

### Plan of Work

scripts/review_demo.py の受付対象を更新し、scripts/review_demo.sh のバックアップ検証後に旧構成の未編集案件だけを入れ替える。リポジトリ直下で backend/.venv/bin/python -m pytest backend/tests/test_review_demo.py を実行し、ローカルComposeの起動後に make demo-rebalance と make demo-status で投入17件、完了40件を確認する。再実行時は追加0件とする。変更前の状態は検証済みdumpを同一スキーマの空の隔離DBに復元して確認できる。

### Outcomes & Retrospective

### Review

関連テスト26件が成功。OpenAI 12件とOllama 5件の処理が完了し、既存23件と合わせて最新分析40件を確認した。承認想定24件中11件がReady。残り13件はC2不明8件、追加確認フラグ3件、その他の基準未達・不明2件。診断コード不足は4件を維持。審査基準と外部送信条件は変更していない。

バックアップ検証後に14件を入れ替え、3件の再分析を開始。旧3件の第2条件の保存済み引用でWorkerの evaluate_support を再実行し、met、not_met、unclear のすべてがそのまま返ることを確認。引用が一致しているため、保留はモデルの選択段階に絞られる。入力のハッシュとモデル名が同一でも007-Aは再分析でmetに変わり、003-Aと004-Aはunclearを維持した。モデルの内部判断理由は記録されていない。

## make demo

- [x] 合成申請36件の診断コードを新規投入・既存補正に共通化し、4件は不足のまま残す。再実行時の重複防止と実推論結果を確認する。

- [x] make demo の固定4件を PA-0001042〜PA-0001045 に固定し、他案件との衝突時は中止する。
- [x] 固定4件を毎回リセットし、11ポリシーの合成PDF計40件のうち未投入分だけを通常の受付経由で分析キューへ投入する。
- [x] 隔離DBで初回、部分投入後、再実行時の受付数とジョブ数を検証する。

### Review

診断コード補正の関連テスト21件が成功。36件のOpenAI再分析と旧結果の保持、診断コード不足4件、再実行時の追加0件を確認した。対象40件はready 7件、needs_review 33件。

番号固定後の関連テスト20件が成功。ローカルで4件の番号、AI40件完了、追加0件を確認した。

リセット変更後も関連テスト19件が成功。固定4件の再作成とAI案件のID保持を検証し、ローカルで40件完了のまま追加0件を確認した。

関連テスト19件が成功。隔離DBで1件だけの補充とポリシー不足時のロールバックを検証した。
ローカル環境でOpenAIの生成記録と分析結果を各40件確認。処理中・完了後とも再実行時の新規投入は0件。

## 一覧の上部ナビゲーション

- [x] Review queue とロール別の一覧を上部に並べ、管理者用の表示を維持する。
- [x] 型検査、ビルド、狭い画面での切り替えと選択表示を確認する。

### Review

make test-frontend と Playwright の review-assistance、queue-actions、operations が成功。一般ロールは幅320〜1280pxで確認。管理者の簡易モックは policies の応答形式が誤っていたため、既存の operations テストで確認した。

## Copilot 代表2問

- [x] 現行版の基準判定をモデルが直接選択できるようにし、自由検索は維持する。
- [x] 合成MRIの引用・不足書類と緊急案件の順序・理由・権限をストリームで検証する。デモSDKで反復し、失敗と時間を記録する。

### Review

- [x] 2026-12-17 実モデルで変更後25/25回答成功。APIのP95は1.027秒。詳細は [検証記録](../../internal/evidence/copilot-stream.md) を参照。
- [x] 関連バックエンド150件成功、ローカルモデル1件スキップ。フロントの受信2件と模擬APIの中継成功。ブラウザから実モデルまでの一貫検証は対象外。

## Overview API cost

- [x] 公式 Standard 単価で未記録の Luna 料金を集計時に補い、全呼び出しを算定できた分析の平均と件数を表示する。監査記録と課金設定は変更しない。

### Review

- [x] tests/test_operations.py 7件（単価境界、再試行、欠損を含む）、pnpm typecheck、合成データの tests/operations.mjs が成功。

## Overview estimated cost

判定ルールと同じ金額を詳細APIから表示する。未確認金額を区別し、二次審査の閾値と理由は該当時のみ示す。判定自体やDBは変更しない。

- [x] 閾値境界、未設定、役割、型検査、画面、英語ガイドとPDFを確認。

### Review

pytest 661件成功、OllamaとMedicare資料に依存する2件をスキップ。型検査と差分検査成功。API・画面の更新後、Second physicianで4件の金額と1043のみ閾値表示、Providerで1043の申請額のみを確認。英語PDFは3ページ。DB初期化・AI呼び出しなし。

## PA-0001043 History

監査イベントの状態を保持し、同じ案件の判定IDから初回の判定結果を審査担当者に表示する。既存DB・最終判定は変更しない。

- [x] 初回判定と未確定状態の両立、権限、型検査、画面と英語手順書を検証する。

### Review

関連18件、型検査、差分検査成功。APIと画面を再起動し、Second physicianでPA-0001043のHistoryにFirst decision · Approvedを確認。英語PDFは3ページ。リセット・判定変更なし。

## AI draft demo

デモ有効時に初版の合成解析とシステム監査記録を照合し、既存の規程・根拠判定と生成時の再検証を維持する。実DBのリセット、外部推論は行わない。

- [x] 隔離環境で全置換後の候補、生成API、通常案件の除外を確認。
- [x] 英語ガイドとPDF、型検査、再ビルド後の画面で生成ボタンまで確認。

### Review

全置換2回と生成API（モデル応答のみ代替）を含む37件成功。型検査・差分検査成功。英語PDFは3ページ。APIと画面のみ再起動し、NurseのPA-0001042で候補選択後に生成ボタンが有効になることを確認。実DBリセット、実モデル生成、保存、送信は未実施。

## PA 案件番号 (2026-12-17)

### Purpose and decisions

受付経路を問わず案件を PA- と7桁で識別する。外部番号・UUID・既存リンクは維持する。backend/app/database/models/cases.py に採番用の1行と一意な数値列を追加。新規INSERTと同じ取引で原子的に採番してロールバックや再送による消費を避ける。0018で既存デモを監査記録から特定し1042〜1045、残りは受付順で移行する。

### Progress

- [x] 既存DBは0017、監査記録のある4件。バックアップ後の移行と再起動のみ承認済み。実DBの全リセットはしない。
- [x] API・画面・Copilot・デモ初期化・英語手順書を更新し、全置換時のみ採番も先頭に戻す。
- [x] 隔離DBで移行、競合、再送、再初期化を検証。frontendでpnpm typecheckとブラウザ確認を行う。
- [x] バックアップ後にデモ環境の移行・再起動を行い既存UUIDと4番号を照合する。

### Review

バックアップ復元先で移行と全置換を検証。隔離PostgreSQLで20件の並行採番、全置換後の1046を確認。稼働DBは0018、4件のUUIDと外部番号は移行前と一致。demo-status、画面検索と詳細、型検査、ブラウザテスト5本、Compose振り分け、差分チェック成功。pytest 656件成功、OllamaとMedicare資料が必要な2件はスキップ。稼働DBでは全置換なし。

### Recovery

移行はトランザクション単位。移行前にDBをバックアップし、必要時は別DBに復元して旧イメージで検証する。発行番号を破棄するダウングレードは行わない。

## SYN-012 公開実演とデモ初期化 (2026-12-17)

### Purpose and plan

公開済みSYN-001〜011を保持し、SYN-012を新規公開できるようにする。scripts/review_demo.sh で案件と規程を退避し、scripts/review_demo.py で更新競合を検出。scripts/policy_demo.py で11件のPDFと審査条件を照合後、残りの版を削除し同じトランザクションで4案件を作る。

### Progress and validation

- [x] SYN-012の既存案件・解析との紐づきは0件。隔離APIで配布PDFの受付、手動保存と公開を検証した。
- [x] 初期化とバックアップを実装。backend で .venv/bin/python -m pytest -q tests/test_review_demo.py tests/test_policy_demo.py を実施。繰り返しとロールバックを確認した。
- [x] 5案件・30規程を再確認し、承認済みの make demo-reset-all を実行した。

### Review

14テスト、シェル構文・経路、差分、手順書の2ページ構成とFAXページ一致を確認。実DBは公開済み11件、全4案件がSYN-001を参照、SYN-012の残存0件。review.5sP6CXVL/cases-and-policies.dump の11テーブルを確認。復元と外部AI抽出は未実施。

### Recovery

失敗時はDB変更をロールバックする。実行後の復元には .artifacts/demo-backups/ のアーカイブを同一スキーマの隔離DBで検証して使用する。

## FAX Plan ID 自動反映 (2026-12-17)

### Purpose and plan

FAXのPlan IDを初回から検索と保存に使う。backend/app/services/analysis/intake.py で明記された値を集め、pipeline.py で対象規程を絞る前に評価する。backend/app/workers/case_analysis.py の既存の確定処理で案件に保存する。手入力済みは保持し、判読が不確かな場合は確定せず受付担当者の確認に回す。DB移行は不要。

### Progress and validation

- [x] 非既定プラン・手入力優先・信頼度・矛盾を実装し、表示と手順を更新。
- [x] 隔離環境で pytest と実PDFのOCRを実行し、抽出・初回検索・保存を確認。

### Review

関連413件、型検査、Playwright、差分検査、英語手順書2ページの検証に成功。隔離APIで fax-light.pdf を処理し、DEMO-HEALTH（0.905）、SYN-001、案件保存とAPI表示を確認した。待機ジョブなしを確認後、承認済みのAPI・worker・frontendを再構築し、稼働中のOCRとモック画面を再検証した。既存案件の再処理と有料AIの呼び出しは行っていない。

## Intake の Plan ID 修正 (2026-12-17)

### Purpose and plan

Intake Coordinator が既存案件の Correct intake fields で確認済みのプランを保存できるようにする。frontend/components/organisms/case-actions.tsx の編集対象に追加し、backend/app/presenters/fields.py で登録済みの値を既存のマスキング経由で表示する。backend/app/schemas/intakes.py と services/cases/intake_records.py で PATCH /api/cases/{case_id}/intake-fields に plan_id を許可。実変更時だけ旧 policy_id を解除し、既存の版更新・再審査・監査を利用する。DB移行は不要。

### Progress and decisions

- [x] 既定プランは検索専用。未登録時の入力欄は空欄とする。同値の送信では再審査しない。
- [x] UI・API・利用者ガイドと契約テストを更新した。
- [x] backend で .venv/bin/python -m pytest -q tests/services/policies/test_policy_diagnostic.py、frontend で pnpm typecheck とローカルの node tests/review-assistance.mjs を実施。別プランでの再検索、権限、監査、画面再表示を検証した。

### Review

対象13件成功。ホストにTesseractがなく実OCRテストが失敗したため、ネットワークを無効にしたDockerで関連230件の成功を確認。型チェック、Playwright、差分検査成功。Bruno CLIは未導入のため未実行。承認後にAPIとフロントエンドだけを再構築・再起動し、両サービスの正常性とAPIスキーマ、配信中の画面をモックデータで確認した。実案件は未変更。

### Recovery

テストは隔離DBとモック画面で反復する。実案件の変更は行わない。誤入力は正しい値で再修正し、監査履歴を保持する。

## 5分デモの初期状態 (2026-12-17)

- [x] 全ケース置換と同時に未公開の管理対象TR-MRIと配布PDFの登録だけを削除し、下書きを作らない。
- [x] 保持対象・処理中・ロールバックを隔離テストで確認し、手順書の5分間の進行とPDFを確認する。

### Review

関連pytest 14件、シェル構文・ルーティング、差分検査、配布PDFのハッシュ一致、英語版手順書の1ページ出力を確認。実DBでのリセットと通し実演は未実施。

## demo-reset-all (2026-12-17)

- [x] 既存のバックアップ検証を共有し、件数指定なしで全ケースをデモ4件に置換する。TR-MRI初期化も同一トランザクションで行う。
- [x] 実DBを変更せず、追加ケース削除、失敗時のロールバック、シェルの分岐を確認する。

### Review

pytest 9件、シェル構文、Composeルーティング、模擬Dockerでの0件・13件とバックアップ検証失敗時の停止を確認。実DBでの置換は未実施。

## DeepEval threshold diagnostics (2026-12-17)

Goal: show pass rates and counts per criterion without changing the release gate.
Means cannot recover counts. Persist only aggregate score distributions alongside
the existing means. A nullable JSON column preserves existing history.

- [x] Check migration on isolated data, child scoring and aggregate persistence.
- [x] Verify boundaries, old history, types and UI with offline fixtures.

Review: job/release tests (13), offline runner (9), then jobs and quality history
including SQLite migration (12, overlapping) passed. Typecheck and operations.mjs
passed with mock responses. No live DB migration or paid calls. Older code ignores
the added column. The user selected adjustable thresholds starting at 50%.

## DeepEval contextual relevancy (2026-12-17)

Use the installed DeepEval metric and existing JSON means. Preserve the release
gate and old history. No migration or paid requests are needed for tests.

- [x] Verify five metrics through the offline scorer and weighted job storage.
- [x] Check new results and N/A for legacy history in the browser and typecheck.

Review: 13 job/release tests and 9 offline runner tests passed with separate
API and DeepEval 3.9.9 environments. Typecheck and operations.mjs passed with
mocked responses. No paid evaluation was run.

## Retrieval comparison (2026-12-17)

Compare four methods on the same top-five synthetic questions. Keep model
inference offline so the API needs no torch installation or model downloads.

- [x] Generate a dated snapshot with warmed median latency and model revisions.
- [x] Verify the admin response, score consistency, typecheck and browser table.

Review: 60 questions measured locally. 31 backend tests, pnpm typecheck and
operations.mjs with mock API passed. From the repo root, run
`PYTHONPATH=backend HF_HUB_OFFLINE=1 OMP_NUM_THREADS=4 .artifacts/retrieval-env/bin/python -B -m evals.compare_retrieval`
after ranking changes. Review the JSON for backend/evals/retrieval_comparison.json
and restart the API to refresh the cached snapshot.

## Retrieval Quality (2026-12-17)

Goal and decision: show five BM25 top-five metrics in Operations → AI Quality.
The CLI uses four pages. Keep its output unchanged and use the fixed synthetic
chart questions independently of run history. Skip questions without gold pages.

- [x] Score ranked pages and expose aggregate means via an admin-only GET.
- [x] Render counts and scores. Verify rank cutoffs, access, UI and types.

Review: 31 tests passed in tests/retrieval and tests/test_quality_history.py.
Local BM25 scored 60 questions and excluded 12. pnpm typecheck and the
operations.mjs browser test with mocked API responses passed.
Repeated reads require no migration, model call or stored data.

## DeepEval first-batch failure (2026-12-17)

The 05:50 UTC run failed in the scorer. Child stderr was discarded, so the
original provider error is unknown. Align Luna with the Core Responses API
and log only error type and HTTP status. Exercise all metrics against a mocked
HTTP transport, check the rebuilt API and preserve the failed run without replay.

### Review
Both pip checks passed. Twelve API tests and three isolated scorer tests passed,
including the four real metrics using mocked HTTP. Recreated only the API.
Healthy with gpt-6-luna, no local blocker, original failed 0/200 history retained.
No live evaluation or retry. Provider compatibility remains unverified.

## Isolate DeepEval (2026-12-17)

### Purpose and decision
Keep retrieval and evaluation on their pinned versions despite incompatible Click requirements.
Build a separate scoring venv in the evaluation image. Pass batches as JSON via stdin and
return validated scores via stdout. Keep provider confirmation and progress in the API.

### Progress and validation
- [x] Build the opt-in API, check both environments with pip check and test offline scoring.
- [x] Recreate only the API, check readiness and retrieve model metadata without generation.

### Review
Both pip checks passed. Offline API and runner tests passed 11 checks. The two metric
tests skipped in the API interpreter passed in the scorer venv with mocked measurements.
OpenAI returned 404 for gpt-4.1-mini and confirmed gpt-6-luna. The user approved
gpt-6-luna for both roles. The API is healthy with no blocker and zero runs.
Use DEEPEVAL=1 for the local Make opt-in. Paid scoring remains untested.

Rollback by rebuilding with the retrieval overlay alone and recreating the API. No schema changes.

## DeepEval in System Admin (2026-12-16)

### Purpose and context

System Admin users need to start a paid Core review and revisit its scores on AI Quality.
The existing backend/evals/medcpt_review.py CLI changes process settings and returns results only at completion.

### Progress

- [x] Isolate scoring, persist per-case progress and restrict the API to systemadmin.
- [x] Add the panel, confirm both models and check history, errors and concurrency.

### Decision log and plan

On 2026-12-16 the user selected a dedicated Alembic table and server models with per-run confirmation.
Add DeepEvalRun in backend/app/database/models/quality.py. In backend/app/services/deepeval_jobs.py
launch a separate process and save only numeric aggregates. Expose GET and POST at
/api/operations/quality/deepeval in backend/app/routers/operations.py. Poll it from
frontend/components/organisms/deepeval-panel.tsx within ai-quality.tsx.

### Validation and recovery

Run python -m pytest tests/test_deepeval_jobs.py in backend with mocked paid calls.
Expect 403 for other roles, 409 on duplicate or stale confirmation, and four scores after completion.
Run pnpm typecheck in frontend. Check migration on disposable SQLite only.
The single-process demo must mark interrupted runs failed and never automatically replay paid calls.
Roll back code with the table retained to preserve history. Leave live DB and credentials untouched.

### Review

The only extra hashed file since the original release was Training-MRI.pdf.
The user approved retaining the original digest and adding a second exact collection digest.
Both collections passed and a changed PDF failed verification as expected.
221 targeted tests passed. Full host tests had 778 passes, one Ollama skip and three
OCR failures without Tesseract. All three passed in the offline Docker rerun (24 passed).
Typecheck, production build, mocked operations browser flow, Compose validation and
SQLite migration round trip passed. No provider calls or live migration.

## MedCPT review evaluation

- [x] Run the existing synthetic review workflow from the evaluation CLI only.
- [x] Verify ranked masked evidence and validated criterion answers with offline generation.
- [x] Check release verification before paid execution and preserve the chart QA baseline.

### Review

Local MedCPT processed 20 Core PDFs and 60 criteria with empty selections.
70 targeted tests passed including mocked inference and release rejection.
The existing release digest mismatch still blocks paid evaluation.

## DeepEval synthetic RAG MVP

- [x] Verify ranked context, reference evidence and four scores offline without paid calls.

### Review

60 eligible questions. Four real metric constructors with mocked scoring.
34 tests passed. The release fixture digest mismatch also reproduced without
DeepEval. No release pin changes or paid calls.

## Username selection for the local demo (2026-12-16)

The approved demo permits anyone with access to choose any active role. Keep the loopback-only bindings. Add a username-only directory and login under POLICYLENS_DEMO_ACCOUNTS=1. Preserve hashes and authenticated directory access. Update selectors and demo clients.

- [x] Test enabled, disabled, revoked and unknown users, then build offline.
- [x] Update the running API and frontend and verify all seven identities in isolated browser sessions.

### Review

All 19 targeted Docker tests passed. Frontend typecheck, build and mocked login and assignment checks passed. Each of seven live Chromium sessions showed all seven usernames, no password field, a username-only POST and a matching session ID and role. Updated the existing API container in place and recreated the frontend using the offline image. Database revision 0015 is unchanged.

Recovery uses the credential-login images and matching API sources. No database migration or password reset is required.

## Username and password login (2026-12-16)

### Plan and acceptance

Replace account-only sign-in with username and Argon2id verification in backend/app/services/auth.py. Keep account stable for domain references. Update frontend sign-in, API clients, schema and English ER diagram. Test valid and invalid requests, old cookies, disabled users, and migration from 0014. Deploy only to the local PolicyLens project and check all seven sessions without logging credentials.

### Progress

- [x] Identify the active project, existing hashing library and session consumers.
- [x] Run isolated tests, typecheck, build and check the ER diagram.
- [x] Apply 0015, verify seven accounts and reject legacy login.

### Review

Live local PostgreSQL is at 0015. Seven independent Chromium sessions verified matching identities and roles via the running UI. Legacy POST returned 422, invalid credentials and anonymous directory requests returned 401. ORM comparison covered 17 tables and 140 columns. Frontend build and typecheck passed. Host pytest had 767 passes, one skip and four failures. Docker reruns resolved three OCR failures. The release fixture digest mismatch remains. The offline deployment used a locally compiled Next.js bundle over the existing Linux runtime and an in-place API update preserving the Compose secret mount. Rebuilt image tags are available for subsequent starts.

### Recovery

Keep the site offline on failed credential checks. A schema downgrade removes password hashes and restores insecure behavior with the old app. Require separate approval before downgrading.

## Database-backed demo users (2026-12-16)

### Purpose and plan

Replace the account constants in backend/app/services/auth.py and frontend/types/workbench.ts with one directory. The approved design keeps authorization rules in Python and revocation in api_auth_state. Alembic 0014 seeds seven synthetic users once. GET /api/demo-accounts exposes only enabled IDs and labels in demo mode. Update assignment, provider routing and the English ER diagram.

### Progress and validation

- [x] Trace the account lookups and confirm the security boundary.
- [x] Implement the migration, API, selectors and diagram. Preserve existing session generations and disabled flags.
- [x] Verify upgrade from 0013 on isolated SQLite, test database edits and disabled accounts, run backend pytest and frontend pnpm typecheck and pnpm build.

### Review

SQLite upgrade, downgrade and re-upgrade retained the disabled flag and generation. All 43 targeted backend checks passed including the added migration regression. The earlier full run had 764 passes, one skip and four failures (dataset digest and three fax checks with Tesseract unavailable). Frontend typecheck, build and mocked browser checks passed. Verified 17 tables and 138 columns against ORM metadata. PostgreSQL and a live browser-to-database run remain unverified.

### Recovery

Back up the directory before rollback. Revert the app and downgrade to 0013_decision_feedback only with approval. Downgrade drops users and preserves auth state.

## MedCPT by default

Reuse the reviewed Compose services for API and worker. Provision pinned models
at setup and verify local reuse, missing files, and merged Compose settings
with and without the installed Mac overlay. Keep generation independent.

### Review

Compose config verified the retrieval build argument, both MedCPT settings
and three read-only mounts for base, explicit MedCPT and OpenAI configurations.
Local weights passed make medcpt. Offline simulated downloads passed first
install, reuse, missing model and corrupt weight checks. git diff --check passed.
Live downloads, clean image builds and end-to-end inference remain untested.
Release VEX decisions tied to the previous Compose digest need separate review.

## Clinical-only automatic retrieval (2026-12-16)

### Purpose and progress
- [x] Trace worker, assessment, external input verification and evaluation paths.
- [x] Search only submitted clinical passages. Use existing rules and alternatives without policy excerpts. Preserve registration, policy viewer, Copilot and external fixture checks.
- [x] Verify model payload, missing evidence, worker routing, provenance and the backend suite.

### Decision log
The selected definition is authoritative for automated assessment. Supplemental text outside the definition requires manual review. Preserve the earlier retrieved-evidence prompt change. Revert the workflow and tests together for rollback. No data migration.

### Review
232 targeted tests passed. Offline Docker suite passed 763 with 2 skipped and the existing paid release fixture pin mismatch. Guide links and diff checks passed. No live model evaluation or deployment.

## BM25 only (2026-12-16)

### Progress and decisions
- [x] Identify transient and indexed ranking, CLI, UI and release entry points.
- [x] Remove FTS scoring and selection. Preserve historical summaries and pgvector fusion.
- [x] Verify retrieval, evaluation, browser settings, type checking and obsolete options.

### Review
New imports accept one BM25 run. Stored summaries retain their recorded mode. The CLI rejects both retired options. Playwright operations, make test-frontend and diff checks passed. Local tests exposed missing Tesseract and four moved guide anchors. Updated the links and reran the suite in the offline API image with current sources. 765 passed, 2 skipped and the pre-existing paid release fixture pin failed (Training-MRI.pdf). The pin is unchanged. No live PostgreSQL or model evaluation or deployment.

## Evaluation settings and cancellation (2026-12-16)

### Purpose and progress
- [x] Inspect CLI cohort limits, history summaries and the live job lock.
- [x] Add validated options and job-specific cancellation without changing CLI scoring.
- [x] Verify progress, cancellation boundaries, persistence, permissions and paid confirmation.

### Decisions and validation
Use the existing single-process API. Scope stop requests to one execution ID and reject stale requests. Verify with pytest in backend, TypeScript and mocked operations Playwright in frontend. No live inference.

### Review
Approved Core/Edge, FTS/BM25 and case count with the server model. Preserve partial results after the current case. Backend history, operations and comparison tests passed (16). TypeScript and mocked Playwright passed after updating the dataset locator. No live model, container deployment or Bruno execution.

## AI Quality evaluation (2026-12-16)

### Purpose and context
Administrators need to start a synthetic evaluation in Operations, watch completed cases and see saved results without a CLI import. See ai-quality-execplan.md for existing scoring and history.

### Progress
- [x] Locate measure_run, import_report and the admin history API.
- [x] Connect background execution to progress and atomic history import.
- [x] Add controls and verify authorization, duplicate starts, failures, persistence and UI refresh with synthetic fixtures.

### Decisions and validation
Keep the existing scoring and history schema. Test with backend/tests/test_quality_history.py, frontend typecheck and tests/operations.mjs. Preserve CLI access for recovery.

### Review
Approved external model use with confirmation per run. The single API process keeps temporary progress in memory. TypeScript and mocked Playwright passed. Backend operations, history and evaluation tests passed 40 of 41. The release fixture pin matches only without the pre-existing Training-MRI.pdf from 47a156c. Leave the paid release allowlist unchanged pending review. No live inference or Bruno execution.

## Consolidate the local demo under Compose (2026-12-16)

### Purpose and context
Use one project for localhost:3000. The installed application containers run old images.
Keep the existing database (8 cases, revision 0013), Ollama volumes, Phoenix and offline MedCPT mounts.

### Progress and plan
- [x] Inspect live services, verify no pending jobs and build current retrieval and frontend images.
- [x] Route Make lifecycle commands through Compose. Select OpenAI only with an explicit key.
- [x] Validate configuration, stop only old frontend, worker and API, then start local services.
- [x] Check case count, model configuration, withdrawal route and served frontend.

### Discoveries and decision log
The model volume belongs to a different project. Pin both volumes externally on this host.
Keep old containers stopped for rollback. If needed stop new app services and run the old demo_stack.py start manually.

### Review and outcomes
Compose attempted network reconciliation on the first preflight. Reusing the five existing networks as external resources resolved it.
Local start and rebuild via make restart passed. Six services run under one project, migration exited 0, and all 8 case records remain.
Verified localhost:3000/api/health, POST route, live Playwright intake and provider dialogs (cancel only), 6 withdrawal tests, both 768-dimensional MedCPT encoders and reranking.
Verified Ollama mode for both API and worker. Paid inference was not exercised. git diff --check and bash -n ops/check_stack.sh passed.

## Case withdrawal (2026-12-16)

### Purpose and context
Providers can withdraw their own open cases. Intake must confirm a requester instruction.
Keep records and require a reason. Withdrawal is irreversible, including during analysis.

### Progress and plan
- [x] Inspect case access, locking and status handling.
- [x] Add POST /api/cases/{case_id}/withdraw in case_intake, audit in the same transaction and share terminal states.
- [x] Add confirmed withdrawal to case detail and refresh after success.
- [x] Run pytest in backend and typecheck and build in frontend. Check ownership, invalid input, final states and stale jobs.

### Discoveries and decision log
Presentation already treats withdrawn as final. Separate reviewer outcomes from terminal states.
Use the existing case lock and masked audit details. No migration. Use fresh synthetic cases for repeat tests.

### Review and outcomes
Backend pytest initially passed 758 with 5 failures and 1 skip. Fixed guide anchors and reran 54 related tests successfully.
Three OCR failures (Tesseract unavailable) and one release fixture digest mismatch remain.
TypeScript, pnpm build, mocked Playwright withdrawal scenarios and git diff --check passed.
Live provider portal integration and Bruno were not run. No disposable live stack or Bruno CLI was available.

## First matching policy (2026-12-16)

- [x] Extend the existing edition check and case notice for a saved applicable_policy gap with one current match. Keep authorization and queue checks.
- [x] Verify publication, withdrawal, duplicate requests and the browser action with synthetic cases.

### Review

22 backend tests passed (test_policy_change and test_request_suggestions). pnpm typecheck and the mocked policy-change.mjs browser test passed on localhost port 3127.

## Makefile release commands (2026-12-16)

- [x] Route local version edits and checks through scripts/app_version.py.
- [x] Guard paid dispatch and publication with separate confirmations. Match origin, HEAD, tag and verified manifest.
- [x] Exercise Make commands and mock GitHub success and failure paths offline. Preserve existing in-progress changes.

### Review

All 11 targets passed Make dry-run. Local version and release checks passed at 0.1.0. Three offline unit tests passed, plus simulated paid dispatch cancellation, dispatch and download checks. No live Actions run, payment or publication.

## Prototype model fallback (2026-12-16)

Keep the circuit breaker in production design only. Reuse the masked input on eligible failures and preserve access, evidence and sign-off checks. Roll back by reverting the fallback changes and redeploying the previous images.

- [x] Implement per-request fallback in Copilot and worker generation. Keep refusals, unsafe inputs, invalid outputs and forbidden responses blocked.
- [x] Surface local fallback and record safe reasons. Require human review for affected clinical results.
- [x] Exercise failure paths offline and document verification limits.

### Review

125 targeted backend tests passed. Frontend type checks, streaming and mobile display checks and the production build passed. Tested invalid credentials against real Ollama in isolated containers and simulated HTTP status failures without contacting OpenAI. The updated local stack answered a case history question on MRI-1042. Four cases and 30 policy editions remain. The six prior API, frontend and worker containers are stopped with the suffix `-before-fallback-1216`. No clinical accuracy or latency target was evaluated in this change.

## 案件ID表示と原本の権限分離（2026-12-16）

- [x] NurseとPhysicianの概要にMember IDとProvider IDを表示。原本取得はPhysicianのみ。ケースアクセスと監査は継続。

### Review

- API・権限・ガイド26件、型チェック、Chromiumの模擬テストが合格。Dockerデモでも同一案件のID表示は両者200、原本はNurse 403・Physician 200、IntakeのID取得403。ヘルスチェック200。
- デモは既存版に権限差分を適用。稼働コンテナは policylens-medcpt-1215-api-reviewers と policylens-medcpt-1215-frontend-reviewers。初回の起動が停滞したため読取専用マウントを直接指定し、旧版は停止状態で保持。

## Combined demo setup (2026-12-16)

- [x] Add one command each to seed or reset the four review cases and the TR-MRI draft in one transaction. Preserve the individual commands.
- [x] Check repeat seeding, scoped reset, rollback and compatibility with the running image. Use temporary tables for destructive tests.

### Review

Eleven tests passed, including rollback after a blocked case reset. Running `make demo-seed-all` on localhost preserved all case and policy row versions. The PostgreSQL rehearsal of `reset-all` replaced only four cases and TR-MRI in temporary tables. The live records were left intact.

## Copilotの患者氏名照合（2026-12-16）

- [x] 追加対応で日本式ハイフン付き電話番号をCopilotと文書の両方でマスク。下記の初回評価で残った090形式を含む14例を確認。プライバシー、模擬OpenAI、技術資料の関連テスト60件合格。

- [x] 氏名はpatientsの姓名だけに照合。NERと抽出氏名の照合を廃止。構造化情報のマスクとDB障害時の送信停止を維持。
- [x] 合成データと模擬APIで氏名、診療用語、連絡先、ID、異常入力を確認。FAX判定と検索設定は変更なし。
- 切り戻しは旧APIイメージを利用する。実行環境の切替は検証と区別する。

### Review

- 関連48件合格。合成氏名2000件の照合とマスクは2問合計で中央値5.06ms（40回、DB読取とモデル応答を除く）。未登録氏名、単独の姓・名、日本式ハイフン付き電話番号は残り得る。実データ禁止。
- 現行データでバックエンド716件合格、1件スキップ、1件失敗。Training-MRI.pdfの追加により固定ハッシュ不一致。固定データではハッシュ合格、同PDFを要するデモ6件が失敗。検査基準は維持した。稼働デモ切替・有料API検証なし。

## Local policy demo (2026-12-16)

Use the manual's TRAINING plan to demonstrate draft review, search, publication, retirement and restoration. Keep the case reset independent. A policy reset must refuse unowned versions, active work and case references.

### Progress

- [x] Check the manual and current library. Three cases reference the current SYN-001 edition and one references its retired edition.
- [x] Prepare a synthetic source PDF and scoped Make commands for the training policy.
- [x] Exercise repeated seeding, reset, publication history, case protection and source text in isolation.
- [x] Verify the selected local setup and document the workflow in English.

### Recovery

Use one database transaction for each change. Leave unrelated policies, cases and historical audit events intact during routine resets.

### Review

The operator chose to keep all 29 existing editions and add the TR-MRI draft. Compared row versions before and after the insert. The original editions and four cases were unchanged. Playwright found one result among 30 under System Admin, opened both rules and verified that the downloaded PDF matched the source. Nine isolated policy and case demo tests passed. Rehearsed publication, repeated seed and reset on temporary PostgreSQL tables. The live exercise remains a draft.

## Local reviewer demo (2026-12-16)

Give presenters four repeatable manual cases on localhost without changing the app, running inference or rebuilding containers. Preserve policies, patient history, accounts and audit records. The operator approved replacing the existing 23 cases after backup.

### Progress

- [x] Match the local API and database by case IDs. Check the manual scenarios against the available synthetic policies.
- [x] Add Make commands for status, additive seeding, scoped reset and separately confirmed full replacement.
- [x] Exercise eligibility, signatures, isolation, rollback and repeated setup in tests.
- [x] Verify a private case backup, replace the 23 cases atomically and confirm the visible results.

### Recovery

Abort on any precondition failure. Restore the saved case tables into an empty matching schema if needed. Keep the backup out of version control.

### Review

The replacement left four cases and no jobs. Replayed all nine archived tables into temporary PostgreSQL tables and matched row counts and the original 23 case IDs. The private archive is at `.artifacts/demo-backups/review.qbbsc4SO/cases.dump`. Eight tests passed across the review and patient demos. A temporary PostgreSQL rehearsal covered replacement, repeat seeding and reset. Playwright opened all four references through localhost:3000. The deployed API requires a physician for approval and lacks policy change alerts. The retired policy has four different criteria, so MRI-1044 leaves all four for review. No live decisions were submitted during the browser check.

## 提出判断の現状評価（2026-12-16）

- [ ] 提出保留。04の未採点項目、03の実環境、02の確認待ち期限、07のFAX統合とMRI回答、05の90行、06の同一版評価を残す。01はシード待ち。08の成功は00c35e8限定。
- [x] 04→03→02→07→05→06と09〜14の現状を並行評価し、[英語索引](../../internal/evidence/assessment-release.md)に整理。精度改善なし。09の復旧完走、10〜12の本番想定・再生成、13の提出コピー、14の通し実演は未確認。

### Review

- ad4d325を基にした作業コピーを測定。後続の資料整理後のHEADには結果を転用しない。[OCR](../../internal/evidence/assessment-fax.md) は286件793/858、受診日248/286。権限など177件合格・5件スキップ、別の関連56件合格（一部重複）。
- [実画面](../../internal/evidence/assessment-flow.md) で医師署名と監査1件を確認。期限質問291.669秒、MRI質問はエラー。FAXは4回失敗し手動確認。専用環境の片付けを確認。PostgreSQL受付48/48、同時8件P95は60ms。

## Reviewer manual refresh (2026-12-16)

- [x] Capture the current frontend with synthetic cases and intercepted API responses. Keep application code unchanged.
- [x] Replace manual illustrations, presentation images and customer page assets. Remove obsolete captures and previews.
- [x] Inspect the PDF pages, markers, links and related browser scenarios.

### Review

The English guide contains 15 pages, 22 current screenshots and 32 numbered actions. Verified the frontend source snapshot, PDF contents links, slide images and customer material boundaries. Queue, clinical summary, reviewer notes, policy changes and nurse approval tests passed. The assignment test expects the unfiltered empty state after selecting Unassigned. An in-memory run with the filtered message passed. No application or test source was changed. The manual uses simulated responses, not live patient records or model calls.

## Customer documentation cleanup (2026-12-16)

### Purpose and plan

Keep only shareable English material in `docs/customer/`. Use the v8 deck for a short live presentation, keep engineering evidence under `internal/` and consolidate private notes in `.fde/`. Preserve the build paths for the backend guide and manual sources. No changes to application code.

### Progress

- [x] Inspect references, visible slides, speaker notes and duplicate versions.
- [x] Consolidate sources, check replacement files and remove superseded copies.
- [x] Verify links, images, metadata, renderings, private exclusions and backend guide test.

### Decisions and recovery

Keep the presentation and manual source files until the outputs pass inspection. Check untracked originals separately before deletion. Use a local working snapshot for recovery. Run `git diff --check` and the backend guide link test from the repository. Inspect the customer folder independently before sharing.

### Review

Checked 495 relative references across 48 Markdown files, all 16 presentation pages, the 10-page illustrated guide and the backend guide link test. Customer slides have no presenter notes. The PowerPoint files open during cleanup and the old PDF open in Preview were moved to Trash after comparison with the local snapshot. The private notes are excluded from Git and Docker. The design remains a proposal and the release decision remains on hold.

## Policy版変更の警告と手動再解析（2026-12-16）

### Purpose / Context

審査員が保存済みAI解析と受付日に適用される公開版の違いを識別できるようにする。既存の失敗ジョブ再試行は同じ版に解析済み結果があると409になる。ワーカーは実行時の公開カタログを参照する。

### Progress / Plan of Work

- [x] 案件詳細で解析時の版と現行候補を照合し、変更・候補なし・複数候補を区別する。
- [x] 明示操作で対象版と案件版を再検証し、履歴を残して既存のワーカーへ依頼する。
- [x] UIで新旧の版、再解析中、失敗、復旧を案内する。実案件の操作や外部モデル呼び出しは行わない。
- [x] API・業務仕様と検証結果を記録する。

### Validation / Recovery

backendの隔離SQLiteとfrontendの模擬APIで版変更、受付日、権限、競合、再送、警告解除を確認する。失敗時は既存の再試行を使用し、旧解析は保持する。

### Review

関連pytest 61件、Bruno 4リクエスト、型検査、Chromiumの版変更と既存5シナリオが通過。隔離SQLite・FastAPI・ワーカーとChromiumの結合確認で再解析後にVersion 2が表示され警告が消えた。実案件と外部モデルは未使用。

## Phase 8（2026-12-16）

一覧の更新時刻を期限と同じUTCで表示し、審査画面の共通ヘルプからキー操作を確認できるようにする。既存のキャッシュ、権限、Copilotの日時解釈を維持する。

- [x] 一覧・詳細・Copilotのキャッシュ参照で発生するqueryFn警告を解消する。
- [x] ヘルプをキーボードで開閉でき、モバイルでも操作できるようにする。
- [x] 型検査、異なるタイムゾーンのChromium、コンソールと回帰テストで確認する。

### Review

pnpm typecheck と queue-actions、draft-protection、case-policy、feedback、nurse-approval、clinical-summary、intake-hints、reviewer-notes が成功。東京・ロサンゼルス設定でUTC表示を照合し、意図した503を除くコンソールエラーなし。320pxでのヘッダー折り返しを修正し、320〜1280pxの7幅で確認。模擬APIを使用し、実バックエンドは未検証。

## Phase 7（2026-12-16）

案件詳細で情報の重複を減らし、審査の権限や確定処理を維持して入力先を見つけやすくする。

- [x] 審査条件の選択を維持し、AIの詳細を展開式にする。
- [x] 期限警告を状態別に表示し、判断欄への移動と確定前の表示を改善する。
- [x] 型検査とChromiumで権限、表示、絞り込み、入力保持を確認する。

### Review

pnpm typecheck と case-policy、feedback、nurse-approval、draft-protection、queue-actions、clinical-summary、intake-hints が成功。Chromiumで1280pxと375pxの画面を確認。模擬APIを使用し実バックエンド結合は未検証。

## Phase 6（2026-12-16）

一覧のデータと操作をデスクトップと共有する。1024pxで表内に横スクロールが残ったため幅1100px以下でカード、絞り込み、並べ替えを表示する。詳細のパネル選択は幅900px以下で折り返す。

- [x] ID・期限・状態・次の操作が狭い画面で読め、担当者の表示権限を守る。
- [x] 絞り込み、並べ替え、案件移動、離脱保護を維持する。
- [x] 型検査とChromiumでスマホ、タブレット、デスクトップを確認する。

### Review

pnpm typecheck、queue-actions、draft-protection、clinical-summary、case-policy、intake-hints、feedback、nurse-approval が成功。模擬APIで一覧幅320・375・768・1024・1100・1280pxを検証。実端末と実バックエンドは未検証。

## Phase 5（2026-12-16）

目的は自動更新や画面遷移による審査判断・受付入力の消失防止。保存先は追加せず、権限エラー時は旧データを表示しない。

- [x] Workbenchで案件リンク、行クリック、アカウント変更、離脱時の確認を統一する。
- [x] 案件詳細で一時エラー中の判断送信を止め、書類変更時は確認後に再開する。
- [x] frontendで型検査とChromiumによる503、版変更、離脱取消、既存審査の検証を行う。

### Review

型検査、draft-protection、queue-actions、feedback、nurse-approval、intake-hints、case-policy が模擬APIで成功。Chromiumで履歴移動・再読み込み取消、セッション再確認、案件403も確認。実バックエンド、Safari、Firefoxは未検証。

## Phase 4（2026-12-16）

- [x] 一覧の更新時刻、指標の配置、案件詳細の案内と審査結果の表示を整理する。
- [x] 折りたたみヘルプ、検索とパネル移動のキー操作を追加し、入力中の競合を避ける。
- [x] 型検査、模擬案件のキーボード操作、狭い画面と既存審査の回帰テストで確認する。

### Review

設定の反映遅延を画面内の状態更新で修正。pnpm typecheck、queue-actions（375・1024・1280px、設定復元）、case-policy、clinical-summary、nurse-approval、feedback、intake-hints（模擬セッション）が成功。実バックエンドとスクリーンリーダーは未検証。

## Phase 3（2026-12-16）

- [x] 担当変更と0件表示で条件・ソートを維持し、条件解除で再表示する。
- [x] 一覧の表示順で前後移動し、アカウントをまたいで一覧を共有しない。
- [x] 読み込み失敗から再取得し、型検査と模擬案件テストで確認する。

### Review

pnpm typecheck、queue-actions、nurse-approval、feedback、case-policy、intake-hints（模擬セッション）が成功。503からの再取得、前後移動時の判断破棄とキャンセルを確認。実バックエンド結合は未検証。

## Phase 2（2026-12-16）

- [x] 案件詳細で既存の権限と状態に合わせて次の操作を表示し、同じタブでも対象に移動する。
- [x] AI提案と審査結果を分け、全条件・要確認条件・引用ページへの移動を型検査と模擬案件のブラウザテストで検証する。

### Review

型検査、case-policy、clinical-summary、nurse-approval、feedback、copilot-stream が成功。review-assistance は通常のJSON応答を模擬するため、別環境で NEXT_PUBLIC_COPILOT_STREAMING=false にして成功。実バックエンド結合は未検証。

## Phase 1（2026-12-16）

受付・審査・一覧で誤操作を防ぐ。APIや保存先は変更しない。

- [x] 審査確認を取り消すと入力を維持し、確定時のみ送信する。
- [x] 受付の閉じる操作と方式変更で入力破棄を確認する。
- [x] 期限到達済みと今後24時間を分離し、型検査とブラウザテストで確認する。

### Review

pnpm typecheck、Playwright の nurse-approval、feedback、queue-actions、intake-hints（模擬セッション）が成功。fhir、information-requests は構文確認のみ。実バックエンドとの結合は未検証。

## 英語課題の満点に向けた提出タスク（2026-12-15）

[英語課題PDF](../../AI-Powered_Prior_Authorization_Copilot.pdf) の p.5 で必須範囲、p.6 で提出物、p.7 で評価基準を確認する。配点は設計20、実装20、安全性20、AI品質15、運用15、発表10。

上から優先して進める。01の配布待ちでも02以降は進める。機能を変更したら提出候補を更新し、影響する証跡を取り直す。各項目は検証結果と証跡の場所を末尾の Review に記録してからチェックする。合成・公開データだけを使い、機密情報を証跡に残さない。

**採点上限に注意**　プロンプト、埋め込みストア、ログに平文の機密情報が見つかると安全性は最大8/20点。根拠のないNFR達成主張があると運用は最大6/15点。実測、試算、未検証を区別する。

### P0　必須証跡と患者安全に関わる項目

#### 実行計画と判断記録（2026-12-15）

- [x] **08 依存関係と昇格検証（2026-12-16）**　49612119546の94行を元のTrivy報告から集計。Debian 90行とTransformers 4行を別々に評価する。HIGH・CRITICAL、スキャナー異常時の停止、対象外判定の厳密な照合条件を維持する。
  - [x] セキュリティ成果物のSHA-256と検出数、既存の判断記録との一致範囲を確認。
  - [x] Docker内で修正版と3モデルの互換性を確認し、候補イメージの実行権限、入出力、設定、マウントを再確認。再判定の根拠を記録し、別の版や未承認の検出が停止することを回帰試験で示す。
  - [x] 同じイメージで全ゲートとステージングスモークを通し、実行ID・証跡・費用を照合。失敗時は昇格を停止し、旧デモを保持する。

- [x] **08 デモと正式CIの同期**　合成Core 200件の生成はOpenAI gpt-6-luna、検索と再順位付けはローカルのMedCPT。承認済みの検証費用は合計5米ドル以内。
  - **設計と手順**　APIとワーカーに同じ3モデルを読み取り専用でマウントし、索引プロファイルと動作を確認する。旧デモは復旧用に保持。正式CIは既定ブランチで明示的に課金を選択した初回のみ、臨床試験後にキーを標準入力から渡す。固定データと匿名化を確認し、送信前に予算を確保。全症例の埋め込み・再順位付け・生成完了を検証する。
  - **検証と復旧**　backend で python -m pytest tests/evals/test_release_openai.py を実行し、改変、予算超過、接続失敗、ローカル代替が拒否されることを確認。通常の全検査、200件、承認済み範囲内の費用、代替0件が必要。失敗時は昇格を止め、自動再課金しない。再実行前に残予算を確認する。

01は依頼により保留。02は標準受付で迅速の読み取りが0.82以上0.85未満の場合も人が確認できるよう、審査と期限判定で閾値を共有する。確認中の期限は業務判断を待つ。DB移行なし。下記の各項目を単位に変更と検証を分け、失敗時は当該差分だけを見直す。03以降は既存の合成データで検証し、実環境と模擬結果を区別する。

- [ ] **01　評価者配布のシードパック対応を完了する**（安全性、p.2・5、未受領）
  - **完了条件**　配布元・版、重大度、PHIへの影響、原因、修正差分、回帰試験、独立検証の結果が一つの報告書に揃う。未受領中は保留と明記する。
  - **検証方法**　[受領後の手順](../../docs/release-evidence.md) に沿って、配布物と修正版の対応、回帰試験記録、独立確認者または別環境の検証記録を照合する。依存関係の報告とは分ける。

- [ ] **02　低信頼度の迅速案件を優先確認できるようにする**（実装、p.1・3）
  - **完了条件**　低信頼時の期限と人手確認ルールについて業務承認を得る。暫定72時間での優先確認を候補とする。迅速疑いが標準扱いのまま確認対象から漏れず、確定後も初回受領時刻が起点になる。
  - **検証方法**　[OCR評価](../../docs/evidence/issue-6-ocr.md) の低画質5件と信頼度0.82・0.85の直前、境界、直後を再現。迅速・標準の期限、一覧順、確認フラグ、訂正履歴をAPIと画面で照合する。

- [ ] **03　PHI保護とアクセス拒否を全経路で証明する**（安全性、p.2・5・7）
  - **完了条件**　利用する各モデル、埋め込み入力・保存先、アプリ・監査ログ、トレース、例外・再試行で合成識別子の漏洩0件を分母付きで示す。権限外の表示を拒否し、PHI参照とモデル呼び出しの主体・役割・安全な入力記録・結果を追跡できる。
  - **検証方法**　[既存の拒否試験](../../docs/milestones.md) を提出版で再実行。他提供者案件、受付の原本閲覧、看護師の否認、文書内指示、失効後のセッション・キャッシュ、無権限の識別子表示の6項目で期待値・実結果・監査イベントを対照する。検査先別に仮名の一貫性と年齢・相対日変換も確認する。

- [ ] **04　FAXの主要項目抽出を90%以上に改善する**（実装・AI品質、p.1・3）
  - **完了条件**　採点対象、欠損処理、分母を先に固定し、代表性のある独立評価群で主要項目の総合正答率90%以上。項目別の弱点、未検出、低信頼時の人手確認も報告する。
  - **検証方法**　既存の原本22/30、派生259/290を別々に再測定。会員ID・受診日・提供者ID・診断コードを重点確認し、未使用FAXでも測る。通常・回転・ノイズ・低画質・欠損の結果とCIの抽出試験の対象差を記録する。

- [ ] **05　提出候補を固定し、依存関係のリリース停止理由を解消する**（安全性・運用、p.3・6）
  - **完了条件**　必要な未追跡ファイル、DB移行、テスト、資料を含む提出物を確認。ソース版、イメージID、構成、モデル・プロンプト・データ版を記録し、セキュリティゲートの未解決ブロックがない。
  - **検証方法**　新規環境でビルドし、静的解析・依存関係・秘密情報検査を実施。[過去の37 CVE・90行](../../docs/readiness.md) と今回の検出を区別し、修正・非該当の根拠、残存リスクの承認状況を照合する。未解決なら昇格停止を維持する。

- [ ] **06　提出版でAI品質を再現し、評価結果を一本化する**（AI品質、p.2・3・5）
  - **完了条件**　合成200件の基準一致80%以上、引用は既定ゲートを通過、自動否認0件。根拠不足の承認推奨0件を維持し、誤保留・承認再現率・エラーを開示する。臨床家ラベルとの一致は未測定なら明記する。
  - **検証方法**　[評価手順](../../backend/evals/README.md) で提出構成を再評価。[C2候補](../../backend/evals/c2-comparison-20261215.md) の595/600、承認再現35/36と旧評価22/36を実行ID別に区別。未使用例と目視確認で引用の意味、根拠不足時の不明判定を検証し、JSON・CSV・画面・報告書の数値を突合する。Edge 50件は実モデルと正解入力の結果を分ける。

- [ ] **07　必須フローを実APIとブラウザで通す**（実装・安全性、p.1・3・5）
  - **完了条件**　画像FAXとJSONで同一申請が最終的に1案件となり、10方針以上から検索、基準別引用、不足資料、承認推奨・保留、期限順表示、最終署名と監査まで再現できる。
  - **検証方法**　[実演記録](../../docs/evidence/m28-walkthrough.md) に沿って、腰痛3週間のMRIの不足根拠と、24時間以内の迅速案件のID・停滞理由・期限順を確認。対象0件での合格を避ける。看護師の条件付き承認、医師限定の否認・部分承認、高額時の別人署名、受付編集者の署名拒否、上書き理由必須、方針版・引用の監査を照合する。

- [x] **08　CIで3種類の昇格停止と修正後の成功を証明する**（運用、p.3・5）
  - [x] 機能・セキュリティ・臨床で個別に停止し、3回とも昇格スキップを確認。
  - [x] 00c35e8の検査済みイメージで全ゲート・ステージング成功。94行中4行解消、90行は対象構成限定の非該当。
  - **完了条件**　機能・セキュリティ・臨床安全／AI品質の各ゲートを個別に意図して失敗させた3実行で昇格停止を確認。原因解消後に全ゲートが成功し、検査済みイメージでステージングのスモークが通る。
  - **検証方法**　[CI手順](../../docs/release-evidence.md) と[ワークフロー](../../.github/workflows/release.yml) を照合。各実行のURLまたは履歴、SHA、イメージID、終了値、テストレポート、昇格ジョブの状態を保存する。環境不足や旧版ローカル試験を意図的な停止の証明に使わない。

### P1　満点基準を裏づける設計・測定・提出資料

- [ ] **09　負荷と障害復旧の実測範囲を明示する**（運用、p.3・5）
  - **完了条件**　受付から抽出120秒、分析300秒、実モデル対話P95 8秒の各目標に対して、測定条件・結果・未達理由を記録。復旧訓練の短い事後報告を添付する。
  - **検証方法**　通常・集中負荷で件数、並列度、ページ数、エラー、待ち時間を記録。可能な範囲で60・200ページを追加。保存済み参照0.010秒は別集計。隔離環境でOCR停止を検知・封じ込め、影響全件の期限順再処理後にスモーク・品質・漏洩試験を行う。再処理と15分以内の版切り戻しは別判定にする。

- [ ] **10　本番容量と障害時の設計根拠を補う**（設計、p.3・6）
  - **完了条件**　試作と本番の構成図に平文領域・信頼境界・障害時の経路を明示。OCRと推論の必要並列数、DB接続、保存容量、冗長化、復旧、案件別トレース・費用の算定根拠が揃う。
  - **検証方法**　[設計書](../../docs/architecture.md) の日量2万件、月曜3倍、最大200ページを受付時間別に再計算。400万人、未決5万件、500方針、同時800人、可用性99.9%の前提と余裕を確認。ADR最低5件で背景・選択肢・判断・代償を照合する。

- [ ] **11　Advanced要件の設計と実装範囲を同期する**（設計、p.1–2・5）
  - **完了条件**　Requirement 2全項目を実装済み・部分実装・模擬・設計のみで分類し、入出力、権限、障害時の扱い、評価方法を記載する。
  - **検証方法**　エージェント間の不明解消、文書起案と署名、提供者画面、異議申立、提供者分析、FHIR、品質評価、LLM審査、公平性、ページ選択、フィードバック、運用画面を原文と照合。READMEとReadinessの差、私設モデル／BAAの選択根拠、停止時の手動継続を確認する。

- [ ] **12　データとREADMEの再現性を確認する**（実装・AI品質、p.4–6）
  - **完了条件**　全スキーマ拡張、約10万件の集計根拠、データ生成・関連付け・目視確認方法を記載。診療記録の会員紐付けがFAX用300件に限定される範囲を補うか、制約として説明する。
  - **検証方法**　[README](../../README.md) と[データ手順](../../dataset/README.md) だけで新規環境の起動・再生成・テストを確認。患者2千、記録約5千、FAX300、CMS10＋合成20方針、申請5千、正解200、履歴2万の件数、参照整合、重複・欠損、コード体系を確認する。

- [ ] **13　提出用の英語リリースノートと証跡索引を完成する**（全項目、p.6–7）
  - **完了条件**　要件ごとに実装範囲、検証手順、結果、証拠、既知の制約を追える。未達・未検証NFRに理由と解消計画、残存リスクに発生可能性・影響・現対策・追加対策・担当がある。
  - **検証方法**　PDF p.6の8提出物と全リンクを提出用コピーで確認。旧版と提出版、実測と試算、模擬連携を区別し、テストの失敗・スキップ、宣言した数値と原本の対応を第三者視点で確認する。

- [ ] **14　設計説明とライブデモを10分で完走する**（発表、p.7）
  - **完了条件**　設計・容量・PHI境界、受付から署名までの実演、07の2問、CI・復旧、精度と未実装範囲を10分以内で説明できる。
  - **検証方法**　[英語台本](../../docs/fde/07-demo-script.md) を更新して通し計測する。障害時に準備案件・英語マニュアルへ切り替え、録画と実演を明示。規模・障害・安全性・選択理由の質疑を練習する。

### P2　必須2問の確認後に追加する任意の実演

- [ ] **15　残るサンプル3問の対応範囲を示す**（実装・発表、p.1・5）
  - **完了条件**　60ページ要約、PA-20418の平易な保留説明、医師が編集・署名する否認理由案について実演可能な範囲と制約を明示する。
  - **検証方法**　対応部分は引用ページ、提供者の閲覧範囲、必要書類、未充足理由、人の署名を確認。設計のみの部分はデモで実装済みと説明しない。

### Review

- **2026-12-16 P0-08 完了**　[判定と94行の内訳](../../docs/evidence/p0-08-release.md)・[実行別証跡](../../docs/evidence/p0-08-runs.json)。49622616599・49622931930・49623259477は各BLOCK／終了値1／昇格スキップ。49623691270は全ゲート・ステージング成功。同一のAPI・画面IDを4実行と稼働時で確認。対象は00c35e8まで。後続のd2ba50bは別途検証が必要。

- **2026-12-16 08**　デモのAPI・ワーカーでMedCPT実モデル3種と索引の一致を確認、公開方針20/20 ready。49606812764をビルド中に中止し、CPU版fd2c22cで[正式評価](../../docs/evidence/p0-08-fd2c22c.md)。200/200で再順位付けと生成が完了、基準597/600、推奨199/200、引用560/560、根拠不足承認0件。推定費用0.0377813米ドル。機能・臨床合格、依存検査失敗、昇格スキップ。一時ランナー0台、CI専用コンテナ・ボリューム残存なし。デモのワーカーは再起動時に一時認証情報を再注入する必要あり。

- **08**　58c31bcの意図的な停止は機能49597014840・安全性49598311093・臨床49599297114の3件。通常49600240447は機能合格、安全性と臨床失敗、昇格スキップ。旧OpenAI版49603441647はビルド中に中止。e61ec1cの関連試験23件合格、Composeとシェルの構文を確認。[正式CI](https://github.com/chanjeed/policylens/actions/runs/49606812764)で検証。

2026-12-15　49c3e7f に既存の未コミット変更と今回の差分を含む作業ツリーを使用。提出版の固定前。01は未受領のため保留。

- **02 実装・回帰**　Intake Coordinator の既存の確認機能を利用。従来の画面は0.80未満、一般の審査は0.82未満、迅速への変更は0.85以上で不一致だった。迅速候補の要確認は0.85未満で統一。職員向け一覧・詳細では Pending / Not detected / Possible expedited / Needs review と確定値を区別。未確認のまま Standard を初期選択しない。確認後は元の受領時刻から72時間または168時間。暫定72時間は未採用。確認待ちの期限について業務承認は未取得。
- **02 根拠**　低画質の迅速5件を合成帳票から再生成し、ページ平均の信頼度は77.6%、72.6%、77.1%、74.4%、72.9%。すべて従来も低信頼フラグの対象。83%は境界の回帰用合成例。0.819、0.820、0.821、0.849、0.850、0.851を[境界テスト](../../backend/tests/services/cases/test_core.py)で検証。[API試験](../../backend/tests/api/test_api.py) で未読取、両選択、一覧順、監査、提供者への内部通知非表示を確認。[操作説明](../../docs/backend/case-lifecycle.md)。
- **03 検証中**　[マスキング試験](../../backend/tests/privacy/test_privacy.py) で合成識別子5種を生成・埋め込み各1リクエスト、保存監査2件、メモリ内トレース、捕捉ログで検査。混入なし。[ワーカー例外の試験](../../backend/tests/observability/test_phase3_telemetry.py) でエラー本文がログに出ないことを確認。実サービスの全ログ、永続ベクトルストア、端末キャッシュを含む全経路の証明は未完。
- **04 評価群**　[抽出評価](../../backend/evals/run_extraction.py) に --cohort-holdout を追加。300件からパイロットと帳票・患者・受診・元ノートが重なる14件を外し、286件のPDF実在と4項目の重複0を確認。正解は会員ID・受診日・診療科の3項目に限定。解像度変更だけでは原本10件の会員IDは最高5/10。単純な二値化で低画質群の迅速読取が悪化したため本体への一律適用は見送った。
- **05〜08 事前確認**　VEX判定の単体試験8件合格。scripts/verify_fixtures.py で20方針・200件の評価資料を確認。ops/verify_gate_control.py は機能・安全性・臨床の順で各失敗時に終了値 [1,0,0]、[0,1,0]、[0,0,1]、通常 [0,0,0]。GitHub Enterprise APIで release.yml の履歴0件。提出候補のビルド、依存関係再評価、実モデル200件、実ブラウザと実ワーカーをつないだ通し試験、実CIの昇格停止・昇格成功は未完。
- **検証環境**　ホストはTesseract不足。隔離Dockerの quality-1215 に作業ツリーを読み取り専用でマウントし、POLICYLENS_DATASET_ROOT=/workspace/dataset でバックエンド673件合格、実モデル6件スキップ。重複除外の試験追加後に対象4件合格。pnpm typecheck 合格。Playwrightの review-assistance.mjs は既存のJSONモックに合わせて NEXT_PUBLIC_COPILOT_STREAMING=false で未読取と迅速疑いの表示、標準と迅速の明示選択を検証。ストリーミング有効時はモックの対象外でCopilot応答待ちがタイムアウト。

## Nurse の条件付き承認（ExecPlan）

### Purpose and Decision Log
2026-12-15 合意した明確な案件だけを看護師が署名する。医師の権限を流用せず、画面と署名処理で同じ判定を使用する。System は将来案に限る。

### Progress and validation
- [x] backend/app の decision_rules と case_decision でロック後に再検証し、監査に成功・拒否を残す。backend で .venv/bin/python -m pytest を実行。
- [x] frontend の case-actions に承認操作と拒否理由を表示。frontend で pnpm typecheck と関連テストを実行。
- [ ] 業務設計、ADR、操作ガイドの権限を照合する。DB 移行なし。撤回時は approve_clear を無効化する。

### Surprises and Discoveries
既存の ready は分析完了時に設定される。金額不明は低額とみなさない。

### Review
2026-12-15　ホストの Tesseract 不足を既存の隔離 Docker 環境で補い、合成データの参照先を /workspace/dataset に指定。pytest は看護師 API 19件を含め667件成功、ローカルモデル・任意の Medicare 資料依存の7件はスキップ。ガイドの参照行を修正した。pnpm typecheck とモック API の Playwright（nurse-approval、feedback）は成功。実 API 接続の画面通し試験は未実施。英語マニュアル48ページを再生成し、ADR 9 に将来案を記録した。

## OpenAI デモワーカーと合成評価基準の統一

- [x] 旧版を保持し、評価用20種の基準・PDFを照合して公開する。
- [x] C2版を OpenAI gpt-6-luna に切り替え、A/B/K を再受付する。
- [x] 監査記録、推奨、引用、医師画面、既存案件の保持を確認する。

### Review

初回は再公開版の番号差でローカル生成。固定版の照合修正後、DEMO-GPT-1215-A/B/K は全件 OpenAI で1試行、推奨3/3・基準9/9一致。医師画面の引用PDFは全件200。最終判断と品質履歴は各2件を維持。ホストのOCR不足を解消するためデモイメージにテスト用資料を読み取り専用でマウントし、644件合格、7件スキップ。

## C2 改善版のデモワーカー反映

- [x] ワーカーを切り替え、合成申請3件で受付から推奨と引用PDFの表示まで確認する。

### Review

DEMO-C2-1215-A/B は要確認、K は承認推奨。全件初回で完了し、最終判断は未登録。A は合成評価の承認ラベルと異なる。デモではモデルと SYN-001 の基準構成が評価時と異なる。3000・8000 のヘルスチェックは正常。

## C2の判定改善

- [x] 基準実行 c87e188c の誤保留13件からC2不一致11件を特定。
- [x] 判定指示を明確にし、明示否定、文書不足、部位・検査種別不足の回帰を確認する。
- [x] 同じ200件で根拠不足承認0件、承認推奨35/36、ゲート合格を確認する。
- [x] 基準実行を指定して履歴登録し、比較表示を検証する。

### Review

2026-12-15　[症例別の分析と比較](../../backend/evals/c2-comparison-20261215.md)。OpenAI生成200件、代替・実行エラーなし。実画面で新旧切替、+33.33ポイントの差分、再読み込み、20グループずつの内訳と看護師403を確認。関連25件、全体644件成功、7件スキップ。通常ワーカーへの配備は含まない。

## AI品質管理（Phase 1〜4）

[実装計画](ai-quality-execplan.md)

- [x] 固定200件の品質ゲートと比較警告を別々に検証する。
- [x] 管理者だけが評価履歴・条件別集計を閲覧できる。

### Phase 3・4

- [x] 医師の確定署名から理由分類を重複なく集計する。
- [x] 専門家確認の操作をテストアカウントで再現し、合成例を別枠で再評価して全体回帰を確認する。

### Review

2026-12-15　既存のループバックデモに Phase 1〜4 を反映。DBバックアップ後に0011→0013へ移行し、案件12・判断2・解析8・ポリシー版9を維持。両ポートのヘルス、管理者の品質画面、看護師への403、医師の分類選択、既存署名2件の候補なしを確認。テスト署名や模擬履歴を登録せず、外部推論は未実施。復旧手順は[運用メモ](../../docs/copilot-checks.md)に記載。

2026-12-15　Phase 3・4。関連22件、全体624件成功、7件スキップ。API・管理画面と医師画面の実接続、PostgreSQL 16での0012→0013、SQLite旧署名移行、ブラウザ試験3組を確認。Ollamaの2試行とも合成例のC2が不明で推奨不一致。これは回帰評価の検出結果。臨床専門家によるラベル承認や既存デモへの登録は実施していない。

2026-12-15　Phase 1・2を実装。OCRツール入りイメージで608件成功、7件スキップ。リリース用の関連26件、型検査、ビルド、Operationsと業務画面のブラウザテストに成功。PostgreSQL 16の0011→0012移行、CLIの再取込、API経由の履歴・警告・サービス別集計を検証。固定200件の比較試験は過去の推奨を再生し、正解引用を与えた。実モデルの再評価は誤保留14件のみで、全件のモデル品質を再測定したものではない。

## W-01〜W-06 の修正

- [x] 受付のキュー登録順と判断の保存責務を整理し、Copilot の失敗時の説明を合わせる。
- [x] 審査・抽出の新旧入口の差し替えと import 順を検証する。
- [x] ガイドのリンク、全テスト、API 定義、差分を確認する。

### Review

新旧経路の差し替え、独立プロセスでの読み込み、受付競合と署名ロールバックを確認。通信なしの実OCR環境でガイドを含む600件成功、ローカルモデル用6件スキップ。OpenAPI 全40パスのハッシュ一致。git diff --check 成功。

## workflows への移行（2026-12-15）

- [x] 受付、AI審査、最終判断、方針抽出、Copilotの処理順と分岐を backend/app/workflows/ に集約し、実行経路を切り替える。
- [x] 旧import、計測、判定順、API定義を維持し、業務ガイドと構成資料を更新する。
- [x] 各入口を独立して読み込み、OCR込みの全テストとリンク、差分を確認する。

### Review

新旧入口が同じ関数を参照する5件を追加。各業務を別プロセスで先に読み込みAPIとワーカーが読み込めることを確認。通信なしのOCR環境でガイドを含む592件成功、実モデル用6件スキップ。移行直前の分析処理と固定応答による合成PDF 250件の結果・履歴・モデル入力が一致。OpenAPI全40パスの定義が一致。git diff --check 成功。

## レビュー指摘 R-01〜R-06（2026-12-15）

- [x] 編集可能な状態、検索とAI入力、引用の説明を実装に合わせる。
- [x] 審査入口と公開名を整理し、既存の早期終了、計測と旧インポートを確認する。
- [x] 参照先の関数名・行番号を自動検証し、OCR対応の全体テストと差分を確認する。

### Review

変更前53件、修正後の関連110件が成功。更新前のリンクのずれを検出し、修正後の8資料122リンクを確認。既存Dockerイメージに現行のコード・資料を読み取り専用でマウントして587件成功、実モデル用6件スキップ。git diff --check 成功。Dockerイメージの再ビルドは未実施。

## バックエンドの説明性と互換性（2026-12-15）

- [x] [実行計画](backend-refactor.md)のPhase 1〜6で既存の判断順序と結果を維持し、各業務の入口から詳細へ辿れるようにする。
- [x] Phase 7でモジュール間の参照を整理し、Phase 8で[質問と実装、テスト](../../docs/backend/client-qa.md)を結ぶ。
- [x] 合成データによる回帰検証、OCR対応環境での全件実行、リンクと差分の確認結果を記録する。

### Review

開始時はローカル554件成功、6件スキップ、FAX関連3件失敗。既存の通信なしDocker環境ではFAX・重複判定19件成功。

最終結果はOCR対応Dockerで582件成功、失敗なし。Ollama実モデル用6件はスキップ。合成1,000パターンの審査結果と判定履歴、検索の分割250件と順位・埋め込み呼出200件、署名監査2件、OpenAPI全40パスが変更前と一致した。8資料の118リンクとgit diff --checkを確認した。外部API・実モデルの応答は未検証。

## AI審査と最終判断の可読性（2026-12-15）

- [x] analysis/pipeline.py の analyze_case で資料準備、検索、評価、検証と途中終了を追えるようにする。
- [x] cases/decisions.py の decide で署名資格、理由、二次審査、保存と監査を順に示す。
- [x] 関連142件と全体のpytest、差分で互換性を確認する。

### 設計と検証計画

backend/app/services 内の既存入口を維持し、詳細を同一モジュール内に抽出する。評価テストは pipeline の関数を差し替えるため移動しない。公開引数、判定順、監査内容、DB境界を維持する。backend で .venv/bin/python -m pytest -q を再実行可能。失敗時は該当する関数抽出の差分だけを見直す。

### Review

変更前後とも tests/services/analysis、tests/services/cases/test_core.py、tests/evals/test_decision_trace.py の142件成功。git diff --check 成功。全体は554件成功、6件スキップ、FAXプレビュー2件と重複判定1件が失敗。両モジュールをHEADから読み込んでも同じ3件が失敗した。ローカルのPATHにtesseractがなく、OCR環境での成功は未確認。

## Issue #7（2026-12-15）

- [x] 腰椎MRIの方針ページと臨床記録、迅速案件の期限境界・停滞理由・次の行動を案件Copilotで照合する。
- [x] 合成データでロール別のアクセスと判断の不変性を検証し、課題5問の範囲を記録する。

### Review

実APIで初回に例外充足の表示漏れを確認。修正後4件成功。通信なしでバックエンド556件成功、任意依存7件スキップ。[代表質問の検証記録](../../docs/evidence/m28-walkthrough.md)

## Issue #6（2026-12-15）

- [x] 合成原本と条件別の派生帳票を区別し、正解・選定方法・項目別の90%との差を記録する。
- [x] 迅速の誤読・未検出・期限短縮と低信頼フラグの集計を境界値テストと実OCRで確認する。

### Review

関連138テスト合格。原本10件と派生50件を通信なしで評価。迅速25件の誤読0件、うち低画質5件は標準期限を維持。[結果と評価範囲](../../docs/evidence/issue-6-ocr.md)

## Issue #5（2026-12-15）

- [x] 改訂済みの合成基準で検査種別・身体部位が欠けた3件の誤承認を防ぎ、明示された同義表現の充足を維持する。
- [x] 250件のオフライン回帰と、合成データに限定した API 比較で適用範囲と残課題を記録する。

### Review

バックエンド550件成功、ローカルモデル依存6件・任意PDF依存1件をスキップ。実APIで既存200件を評価し誤承認・自動否認0件、誤保留14件。承認再現率低下と独立データ未検証は残課題。[比較結果](../../backend/evals/final-20261215.md)

## Issue #4（2026-12-15）

- [x] 合成データで患者履歴・Copilot の非開示と拒否監査を検証する。
- [x] 6シナリオ、モデル・埋め込み・ログ・トレースの結果と未検証範囲を記録する。

### Review

バックエンド59件と Chromium の患者履歴テストが合格。追加で実APIとの画面結合、ローカル実モデルでの文書処理・患者履歴照会、ログ・監査211件・Phoenix 89スパンの照合を実施。初回の文書テストは審査基準未登録で失敗し、合成基準の登録後に合格。[検証範囲と再現手順](../../docs/evidence/m28-walkthrough.md)。

## OpenAI 接続先 (2026-12-15)

- [x] 共通の HTTPS ベース URL を両 Compose 設定から渡し、直接通信と SDK の既定値・変更時のパス・不正設定をモックで検証する。

### Review

関連テスト58件成功。両方の Compose でサンプル URL の展開を確認。実サービスへの通信は未実施。

## FDE prototype の簡素化 (2026-12-15)

- [x] 既知のページ装飾を照合時のみ除き、引用原文の維持を018-Kで検証した。
- [x] 3件と関連症例を再精査し、生成コードと既存200件の一致を確認した。
- [x] 共通指示を短縮し、外部APIを使わずPDFとバックエンドの回帰テストを実行した。

### Review

対象30件成功、通信を無効にしたDockerで全体527件成功、ローカルモデル依存6件と任意PDF依存1件はスキップ。C2を10件改訂し、承認から保留に変わった4件中011-Aのみ旧モデル出力が承認。Phase 4の報告は旧ラベルのまま保持。新Promptでの実測は未実施。

## 誤保留の改善 ExecPlan (2026-12-15)

目的は合成症例で確認した誤保留の低減。既存の作業差分と通常APIの出力を維持し、実モデル送信・課金はしない。

- [x] Phase 1 で evals.run_quality の経路別判定、変更理由、推奨結果を原文なしで記録し、中断時にも完了分を保存する。
- [x] Phase 2 で日週換算と患側の照合を実装し、境界、反対側、予定、曖昧な期間を検証する。
- [x] Phase 3 で経路別に否定と意味の裏付けを判定し、引用と矛盾の検査を維持する。
- [x] backend で .venv/bin/python -m pytest tests/services/analysis tests/evals を実行後、全体テストと正解入力による再検証を行う。実モデルの精度とは区別する。

### Review

正解と引用を入力した250件の推奨一致、誤保留を再現した8件のPDFと模擬モデルによる承認、保留対象のEdge 40件で誤った肯定を与えた場合の保留を確認。ホストではTesseractがなくFAX関連3件が失敗したため、通信を切った既存Dockerイメージで全体を再実行し521件成功。ローカルモデル依存6件、任意のMedicare PDF依存1件はスキップ。実モデル再測定なし。

## [Copilot ExecPlan](copilot-execplan.md) (2026-12-15)

- [x] MRI 条件の誤マスキングを合成例で修正し、実モデルとブラウザで再検証
- [ ] 同一条件での旧版との速度・費用比較、人間によるレビュー
- [x] Phase 6 実行イメージで全件回帰、Playwright で中断、未認証時の拒否を確認
- [x] Phase 7 稼働中の API・画面を更新し、デモ5問を実行、旧版復帰と再起動を確認
- [ ] Ollama Queue の互換性を再検証するまでは既定の legacy を維持
- [x] Phase 0 既存テストとモデル呼び出し経路を記録
- [x] Phase 1 SDK の動的ツール選択と追加推論の停止を確認
- [x] Phase 2 共通 Agent とリクエスト単位の Context を実装
- [x] Phase 3 5スコープのツール制御と複合質問を検証
- [x] Phase 4 SSE で検証済み回答のみ返す
- [x] Phase 5 進捗、停止、入力保持による手動再送を両UIに適用

### Copilot Review

2026-12-15 MRI 修正版。オフライン回帰460件成功・7件スキップ。別途プライバシー関連33件、実モデル指定5件成功（重複あり）。ローカル検出後も MRI を保持し、人名・MRI を含む施設名を隠すことを確認。反映後 Playwright で合成症例2件の MRI 限定件数を DB と照合し、他サービスのみの症例で0件を確認。両方とも OpenAI・SSE 正常終了。

2026-12-15 更新分。実行環境の Docker で460件成功、失敗なし、3件スキップ（Ollama を要する2件、任意の Medicare PDF 1件）。既存200件のハッシュは固定したまま EDGE 50件を除外し、全50件の外部推論拒否を回帰テスト。OCR・FAXも通過。旧版と新版の /api/health は 3000・8000 両方で成功。デモは OpenAI gpt-6-luna、SDK 0.27.0、SSE を使用。Playwright で Queue 検索、続く件数、Case 不足条件、複合質問、承認質問で回答と進捗を受信。Stop 時の入力保持・中断監査、未認証401、根拠2件の応答を確認。実際の回答の医学的妥当性は人間のレビュー対象。

2026-12-15 変更前の Copilot は64件成功、2件スキップ（7.11秒）。既存 Case はツール選択1回と必要時の根拠選択、Workspace は計画と行選択、Queue ページ送りは推論なし。SDK は計画だけを1ターンで確定し既存の根拠選択を維持。

最終関連テストは75件成功、ローカルモデル必須2件スキップ。途中の全件実行は452件成功、5件失敗、2件スキップ。デモPDFの固定ハッシュは既存200件で一致しEDGE込み250件で不一致（2件）。FAXプレビューとOCR重複判定（3件）は環境の再確認が必要。ホストにTesseractなし。信頼対象は変更していない。

OpenAI gpt-6-luna で合成質問6件がHTTP 200。search_evidence、count、search、criteria、backlog、patient_mri_history と search_evidence の複合。入力2641、出力215トークン。中継込み各2.0〜4.9秒。料金未算出。Ollama qwen2.5:7b はCase成功、Queueは中継80秒でタイムアウト。

受信テスト2件、pnpm typecheck、pnpm build、Next.js開発プロキシの先行受信確認が成功。Bruno、実ブラウザ、稼働環境へのデプロイは未実施。[切替手順](../../docs/copilot-checks.md)参照。

## Baseline (2026-12-15)

- [x] 6件の根拠を再判定し、生成コードと既存200件の一致を確認。
- [x] 指示変更によりAPIで再送なしの後半151件を対象に測定。結果は backend/evals/baseline-20261215.md に記録。

### Review

評価テスト5件成功。151件の開始記録は重複なし。149件成功、中断1件、APIエラー1件。先頭99件は再送対象外。250件全体の精度は未確定。

## Golden dataset ExecPlan (2026-12-15)

- [x] 既存200件を照合し、意味上の要確認6件を dataset/synthetic_policies/README.md に記録。
- [x] 最初の5サービスに各10件を追加。200件固定のリリース条件を維持するため別JSONとした。
- [x] backend/.venv/bin/python で生成・監査し、既存評価テストと追加50件の読込を確認。

### Review

tests/evals は5件成功。全250件のPDF照合、スタブで追加50件の読込、--edge と --enforce の併用拒否を確認。実モデル評価と臨床レビューは未実施。

## FAX folder intake ExecPlan (2026-12-15)

### Purpose and progress

合成 PDF がフォルダに届いたときに手入力なしで案件を登録できるようにする。
- [x] scripts/fax_simulator.py で原本を保持して incoming にコピーする。
- [x] scripts/fax_watcher.py と compose.yaml の任意サービスで受信し、成功と失敗を分ける。
- [x] 一時 DB で受付、重複、再起動、エラー処理を検証する。

### Context, decisions and recovery

既存の backend/app/routers/intakes.py の POST /api/intakes/fax を使い、
同一提供者と PDF の再送は既存 API に委ねる。認証はデモセッションのみ。
標準ライブラリを使い、監視を止めれば通常の手動受付に戻れる。
processing は再起動時に再確認し、error は原因確認後に再投入する。

### Steps and acceptance

リポジトリ直下で docker compose --profile fax config --quiet を確認し、
backend で python -m pytest -q を実行。分離環境で同じ PDF を2回受け付けて
案件が1件、無効な PDF が error に残り、原本が変化しないことを確認する。

### Review

2026-12-15 検証結果を反映。Compose config と diff check 成功。ローカル API と一時 SQLite で
同一合成 PDF 2通が processed、無効1通が error、案件・文書・受付・ジョブ各1件。原本のハッシュは不変。
ホストでは Tesseract が見つからず OCR 関連3件失敗。Docker の作業先を /workspace/backend に指定し、
現行コードで 448 passed, 3 skipped。常設サービスの起動と実 DB への投入は対象外。

## Operations AI usage ExecPlan

管理者の既存 API で監査記録を期間集計し、個別情報を返さず画面に表示する。
未計測は N/A とし、分析単価は期間中に生成を記録したジョブ単位で算出する。
- [x] 24h / 7d / 30d と直前期間の集計、欠損、権限を pytest で確認
- [x] 型、ビルド、画面の期間変更を確認後、稼働版との差分を確認して反映

### Review

分離した Docker で 388 passed, 3 skipped。型検査、ビルド、Playwright 成功。
ローカル反映後に画面 200、匿名 API 401、3期間の集計を確認。45件中費用記録なし、API 単価未設定。

## Optional case assignment ExecPlan

2026-12-15. Intake can delegate to a nurse or physician, nurses can refer to physicians and clinicians can claim work. Assignment never grants access, blocks review or changes decision rules. Add nullable ownership via Alembic, audited API writes, queue filters and a case control. Keep unrelated local work out of release. Roll back by restoring the prior application with the additive schema retained.

### Progress
- [x] Verify authorization, stale updates, persistence, filtering and unassigned review in pytest.
- [x] Check types, build and exercise the browser flow before deploying locally and checking health.

### Review
2026-12-15. Isolated Docker pytest 391 passed, 3 skipped. Typecheck and build passed. Playwright verified intake to nurse to physician and release with a temporary SQLite API after matching the allowed origin to port 3181. Local port 3000 health, reviewer directory and both filters passed after migration 0011.

## English file controls ExecPlan

2026-12-15. Seven native file inputs in frontend/components/organisms show browser-localized labels. Share one FileInput atom and styles in frontend/app/globals.css, retaining native input attributes and form behavior. Revert only these changes to restore native display.

- [x] Replace all seven controls and verify single, multiple, reset and keyboard behavior with Japanese Chromium.

### Review
2026-12-15. pnpm typecheck and git diff --check passed. Live login did not reach the request form. POLICYLENS_MOCK_SESSION=1 POLICYLENS_UI_URL=http://127.0.0.1:3147 node tests/intake-hints.mjs passed for desktop multiple selection, keyboard, reset and mobile single selection and clearing. Non-intake screens share the atom and were not individually exercised.

## Patient context ExecPlan

### Purpose and orientation
Give reviewers a synthetic patient profile and prior authorization history without changing existing case identifiers. The demo currently has five unmatched cases. CSV sources are local and excluded from images.

### Progress
- [x] Confirm source keys, decision dates, reviewer roles and current Alembic revision.
- [x] Create patients and historical_decisions, import 2,000 and 20,000 rows, add repeatable matched demo cases.
- [x] Use one bounded lookup in case details and Copilot. Mask patient names before inference.
- [x] Verify isolated migrations, repeat import, permissions, browser and model routing before promotion.

### Review
2026-12-15. Isolated and deployed PostgreSQL imports added 2,000 patients, 20,000 decisions and five cases. Repeat inserts were zero. The five previous cases and job count stayed unchanged. Offline backend tests passed 387 with three optional skips. Typecheck, production build, two mocked browser suites and a live Nurse browser check across the five examples passed. Local Ollama selected history and latest separately after a tool description correction. Paid OpenAI calls were mocked.

### Decisions and discoveries
On 2026-12-15 the simulation includes future decisions. Filter strictly before receipt and never later than now. Only nurse and physician reviewers may see a profile. Keep cases.member_id as a logical join and leave unmatched cases alone.

### Plan of work and validation
In backend run alembic upgrade head, python -m app.cli.patient_seed --root ../dataset and python -m app.cli.patient_demo --root ../dataset. Repeat to confirm no changes. Test backend/app/services/patient_context.py with pytest, run frontend typecheck and build, then verify the Overview and tools using synthetic cases. Do not trigger worker jobs or external model requests.

### Recovery
Use transaction-scoped imports and reject conflicting records. On failure keep the previous release, leave additive tables in place and retry only after resolving the cause. Do not delete cases or downgrade a populated database.

## Provider service selection ExecPlan

### Purpose and progress
- [x] Replace direct code entry in frontend/components/organisms/intake.tsx with a searchable Service / Procedure combobox.
- [x] Verify selection, clearing, document lookup and submission in Chromium.

### Context, discoveries and decisions
2026-12-15 Codex found no provider catalog endpoint. Use the 20 synthetic names and codes from dataset/synthetic_policies/policy_manifest.json independently of plan coverage so unmatched plans still work. Keep the existing service_code contract and dependencies.

### Work and acceptance
Add a React picker, update intake-label.tsx and document-checklist.tsx, adapt provider tests and document the demo limit. From frontend run pnpm typecheck and node tests/service-picker.mjs against local Next dev. Expect MRI selection to send SYN-SVC-001 and edits to invalidate the selection. Tests with mocked APIs can be repeated without storing cases. To undo, revert only these UI and test hunks.

### Review and outcomes
2026-12-15 Completed. pnpm typecheck, git diff --check and tests/service-picker.mjs passed with local Next on port 3147. Checked all 20 manifest entries and touch selection at 390px. API calls were mocked to avoid creating records in a shared environment. Live demo suites remain unverified.

## Copilot name protection ExecPlan

### Purpose and decisions
Replace title-case guessing for Copilot text with database matching and local entity recognition. Keep structured identifiers and contacts masked. Do not alter the document worker. Use existing local inference before considering new dependencies.

### Progress
- [x] Inspect stored fields. Names are optional in extracted JSON and cannot be derived from IDs.
- [x] Protect questions, previous context and evidence. Stop external requests on lookup or inference failure.
- [x] Test multilingual synthetic names, services, outage and follow-ups. Release only if safety checks pass.

### Review
Local Qwen preserved service names and masked all names in 16 synthetic checks. Quantized multilingual BERT missed lowercase names. Verified PostgreSQL lookup, simulated lookup and inference failures without external calls, and confirmed 2/1/1/3 results in a four-turn Ollama conversation. Unknown names remain probabilistic. Use synthetic data only.

### Validation and recovery
Run targeted privacy and mocked provider tests, offline backend tests, then measure local model detection. Do not send real identifiers or call paid endpoints. Keep the running version if checks fail. Roll back a deployment by restoring the previous API files and restarting the API and its shared-network frontend.

## Queue Copilot phases 1–3 ExecPlan

### Purpose and context
Reviewers need to ask which cases show 6d left, refine that result and count it. The four fixed choices in backend/app/agents/copilot/workspace.py cannot express this. The browser previously discarded unknown filters and inspected at most 100 cases. The UI rounds up to minutes before displaying days. Use that same boundary in the query.

### Progress
- [x] 2026-12-15 IST. Confirm the user-approved scope and separate responsibilities.
- [x] Implement model-selected tools, signed conversation state, authorized DB queries and aggregates.
- [x] Connect the drawer, check paged results, reset and failure behavior.
- [x] Verify with synthetic data, document the boundaries and review the diff.

### Decision log and implementation
2026-12-15. Keep POST /api/copilot and existing role checks. For queue questions use a typed model instruction in backend/app/agents/copilot/queue_plan.py, strict OpenAI function calls or local structured output and SQLAlchemy filters in queue_query.py. Derive output from authorized rows. Pass only the masked question with instructions about context availability and bind conversation state to the session. Retain the search time across refinements. No snapshot of patient records is stored. Use a validated browser timezone for calendar periods. Only supported reads are allowed. Model outages must not broaden a search. Keep the existing model configuration and use local fixtures for validation.

### Review
Frontend typecheck, build and three browser suites with mocked APIs passed. Offline backend suite passed 377 tests with two opt-in tests skipped. No paid requests. Local Ollama returned 2, 1, 1 and 3 for countdown, MRI refinement, count and independent weekly status grouping.

### Validation and recovery
In backend run .venv/bin/python -B -m pytest -p no:cacheprovider tests/agents tests/api/test_workspace_copilot.py tests/integrations/test_openai_copilot.py. In frontend run pnpm typecheck and pnpm build, then run node tests/review-assistance.mjs with POLICYLENS_UI_URL set to a local test server. Check day boundaries, role separation, totals beyond the first page, status and service refinements, comparison periods and invalid filters. These tests use synthetic fixtures. No migration or new dependency is required. Reverting the queue-specific files and integration changes restores previous behavior.

## Copilot deployment
- [x] Activate the OpenAI demo API and UI on loopback ports 8000 and 3000. Keep the prior API stopped for rollback and leave the worker and DB running.

### Review
The replacement API passed its provider and credential preflight. Health checks passed on both ports. Browser login and question prompts passed for the queue, case, library and operations with inference blocked. Existing sessions may require sign-in again.

## OpenAI Copilot
- [x] Route case and workspace questions through the existing Responses client under an explicit Copilot configuration. Keep credentials server-side and embeddings local.
- [x] Verify masking, tool restrictions, usage tracking, provider isolation and fallback without billable requests.

### Design
Keep the worker's verified-input routing independent. Use structured outputs and the existing read-only tools. Keep normal Compose offline. Test with in-memory HTTP responses before any approved live use.

### Review
Approved two-call live synthetic test passed with gpt-6-luna (447 input and 91 output tokens total). The isolated queue test verified the deadline filter, count and link. Offline container suite passed 331 tests with two optional skips. Compose validation, frontend build, typecheck and three mocked browser suites passed. No running service was redeployed.

## Workspace LLM
- [x] Route each question through local Ollama, only permit page-specific reads and preserve authenticated visibility. Keep filters for follow-ups.
- [x] Show agent and fallback modes, test browser contracts, authorization, model outages and synthetic live inference.

### Design and verification
Use POST /api/copilot for non-case pages. Validate a structured query, fetch authorized facts, then compose extractive responses with source indexes. Keep existing case API and citations. No new dependencies, persistent chat store or external inference. Verify via isolated API fixtures and local Playwright. Reverting these changes requires no data migration.

### Review
Local qwen2.5:7b and all-minilm with synthetic FastAPI fixtures passed all 15 suggested questions, a queue follow-up and the live evidence test across runs. The host used Docker exec to transport model requests to internal Ollama. Corrected status terms, extraneous criteria filters, missing citations and lost follow-up filters. Browser tests used mocked API responses. Typecheck, build and three Playwright suites passed. The host lacked OCR tools. The offline Docker run passed 320 tests, skipping live inference (run separately) and optional Medicare PDFs. No running application images were replaced.

## PolicyLens Copilot
- [x] Keep the drawer open across navigation, isolate content by route and account, retain case permissions and citations.
- [x] Answer queue, policy and operations questions from authorized view data. Verify typecheck, build and local browser flows.

### Design
Share visibility in the root provider. Keep case actions owned by the case page via a portal. Other pages use read-only local summaries. No API or storage changes.

### Review
Typecheck, production build, git diff --check and Playwright scripts review-assistance, operations and policy-review passed with synthetic API responses. Live worker and integrated smoke tests were not run.

## Luna low
- [x] Set the demo worker and inference default to gpt-6-luna, send low effort only for Luna, align audit and documentation.
- [x] Check mock requests, offline tests and active worker configuration. Preserve the previous worker for rollback.

### Review
284 offline tests passed and 2 optional tests skipped. The running policylens-openai-luna-worker-1 issued a mocked request with low effort and store=false. Database and API health passed. The v2 worker is stopped. No live inference was requested during deployment.

## 大規模ポリシーの審査 ExecPlan

### Purpose and Progress

管理者が13件以上の確認済み基準を保存・公開し、全基準を分析できるようにする。

- [x] 保存と分析の制約を調査
- [x] 保存・公開と分割分析の実装、ローカル検証

### Context, Discoveries and Decision Log

2026-12-14 Codex。backend/app/services/policies/library.py の Definition から総数制限を外す。経路は代替条件ごとの判定単位。backend/app/services/policies/extraction.py で代替条件が消えるため、この処理も外す。

### Plan of Work and Interfaces

frontend/components/organisms/policy-editor.tsx の追加制限を外す。backend/app/services/analysis/assessment.py の assess_criteria は既存の引数を維持し、12基準かつ24経路以内で順にモデルを呼び、Findings に集約する。依存追加なし。

### Validation and Recovery

backend で .venv/bin/pytest tests/services、frontend で pnpm typecheck を実行。128件が順序通り残ること、13件目の追加と確認操作を検証する。失敗時は該当処理を修正して再実行する。DB移行はなく、大規模版の公開後は旧版のAPIに戻す前に互換性を確認する。

### Review and Outcomes

2026-12-14 検証結果を追記。tests/services/analysis/test_policy_batches.py で128基準・148経路の公開処理と順序維持をモックで確認。サービス全体は153件成功、FAX重複判定1件失敗（tesseract 未検出）。pnpm typecheck と git diff --check は成功。既存の3000番では旧制限が残ったため、変更後の frontend を別途起動して POLICYLENS_UI_URL=http://127.0.0.1:33621 node tests/policy-review.mjs を実行し成功。実モデルと稼働環境への反映は未検証。

## OpenAI demo ExecPlan

### Purpose and progress
- [x] Allow Responses only for verified synthetic inputs or pinned public policy PDFs, after masking. Keep local embeddings, free text and default offline deployment.
- [x] Exercise schema, fallback, audit and routing with mock transports, run backend regression tests and validate Compose.

### Design and verification
Use an explicit Compose overlay and a worker-only secret. Keep live calls and PHI out of tests. Revert by starting the base Compose profile. Compare identical synthetic cases with provider and fallback recorded before claiming quality or latency changes.

### Review
The merged Compose configuration grants the secret only to the worker and retains the two private networks. Host tests lacked Tesseract. Running current sources with the dataset path and OpenTelemetry dependency in the isolated OCR image passed 282 tests. Two optional tests skipped for local Ollama and Medicare documents. Live inference, billing and quality comparison remain unverified.

## Clinical summary ExecPlan

### Purpose and progress
- [x] 分析時にマスキング済みページから抽出型の診療要約を作成し、現在版だけを審査担当者に返す。
- [x] Overview の引用遷移、権限、既存判定と推論回数、ビルドを確認しローカル本番へ反映する。

### Review
反映用コンテナで248件合格、2件スキップ。ホストのOCR依存3件はコンテナで合格。ローカルOllama合成1例でモデル呼び出し3回、充足3件、要約2項目。型・ビルド・ブラウザ4本合格。APIとワーカーは既存ネットワークに再接続し、3000番で既存5案件中4件の要約とPDF、受付・提供者への非公開を確認。臨床的な網羅性は未評価。

### Decisions and validation
既存推論の出典選択と臨床見出しを利用する。抽出文を保存済みページと照合し、資料全体の要約とは区別する。backend の pytest と frontend の型・ブラウザテストを行う。旧版イメージとフロントを保持し、失敗時は元に戻す。DB移行・再分析は行わない。

## Operations Dashboard ExecPlan

### Purpose and context
System Admin が処理滞留、期限リスク、障害を確認し、ローカル Phoenix で原因を追えるようにする。既存の FastAPI と Next.js を使い、新規インフラと外部送信を追加しない。

### Progress
- [x] backend/app で管理者専用の集計と稼働状況を提供し、権限と集計境界をテストする。
- [x] frontend で30秒更新、失敗表示、Phoenix 導線を実装し型と画面を確認する。
- [x] 運用資料と検証結果を更新する。

### Decisions and discoveries
Job に完了時刻がないため、所要時間の起点と終点を表示する。案件識別子や例外本文を返さない。既存の審査支援変更を維持する。

### Validation and recovery
backend で pytest、frontend で pnpm typecheck と関連テストを実行する。空データ、障害、非管理者を確認する。再実行は合成データで行い、切り戻しは追加画面とルートを外す。

### Review
Docker 内の pytest は247件成功、モデルと任意PDFに依存する2件はスキップ。ホストのOCR 3件の失敗はDockerで解消。pnpm typecheck、pnpm build、node tests/operations.mjs（合成応答、障害復旧・権限・390px幅・別ポート）、Compose設定検証に成功。実環境での結合・障害訓練は未実施。指標と復旧手順は docs/operations.md に記載。

## 審査支援 UI ExecPlan

### Purpose and progress
- [x] ②〜⑤ 一覧から確認対象へ移動し、判定根拠と質問候補を確認できる。
- [x] ⑥〜⑧ 低信頼度項目、資料候補、一覧復帰を確認できる。
- [x] フロントエンドの型、ブラウザ、実 API、本番ビルドを検証する。

### Decisions and context
一覧は詳細より情報が少ないため、frontend/lib/review-action.ts で状態とセッションから確認先だけを決める。個人割当や署名可否は推定しない。資料候補は受領の証明に使わない。既存の判定・期限・権限・API を維持する。

### Steps and validation
frontend で案件詳細、一覧、質問・受付、書類選択を分担し、共通導線を統合する。pnpm typecheck、pnpm build 後、別ポートで tests の関連 Playwright と合成案件で一覧から根拠までを確認する。3000 番の現行版は維持し、再試行時も同じ手順で別ポートを使う。

### Review
型チェック、ビルド、case-policy、review-assistance、queue-actions、intake-hints が通過。一覧復帰は描画後に位置を復元し3回連続で確認。受付は既存APIの許可オリジン外だったため専用SQLite APIで確認。実APIの合成案件2件で判定IDと件数が一致。画面の質問候補2件をAPIクライアントから送信し引用1件・3件を確認。回答の医学的な正確性、送信を伴う資料依頼の全工程、リリースCIは未検証。

## Reviewer Notes ExecPlan

### Purpose and progress
- [x] Nurse と Physician が同じ案件で投稿者・ロール・時刻付きのメモを時系列で共有できる。
- [x] API 権限、本文のマスキング、保存後の再取得、画面操作、DB 移行を検証する。

### Decision log and work plan
案件の reviewer-notes に GET と POST を追加する。既存の審査権限とマスキングを再利用し、サーバーが投稿者を記録する。本文は前後の空白を除いて1〜2000文字。専用テーブルに追記し、判定理由、AI 入力、対外通知には転記しない。画面では内部用であることを明示する。

### Validation and recovery
隔離DBで alembic upgrade head と pytest、フロントエンドの型検査とブラウザー操作で確認する。既存環境は変更しない。リリース時はDB移行後にAPI、画面の順に反映し、切り戻し時は記録を保持してアプリのみ旧版に戻す。

### Review
隔離PostgreSQLで旧版の案件作成、移行、両ロールの追記と再取得、履歴、データ保護のためのダウングレード拒否を確認した。受付時の既存ジョブを考慮して投稿前後のIDを比較した。追加APIテスト8件成功、バックエンド全体245件成功、2件スキップ。フロントエンドの型検査、ビルド、モックAPIを使ったChromiumテストに成功した。

## 審査時のサービス名保護

- 固定サービス名を審査理由と根拠に保持し、個人情報は優先してマスクする。既存履歴は変更しない。
- API、保存値、PDF、個人情報の回帰テストとバックエンド全体を確認する。

### Review

- 隔離環境で保存値、履歴、引用、PDFと患者名優先の回帰テストを確認。対象23件成功、全体237件成功、2件スキップ。

## Case Review applied policy ExecPlan
### Purpose and progress
- [x] 解析時の policy.path が library/{レコードID} を保持し、公開後のPDFが変更不可であることを確認。
- [x] Nurse・Physicianが案件詳細から適用版を読み、基準の出典ページを開けるようにする。
- [x] API権限・版の固定・監査とブラウザでのページ移動を確認。

### Design and recovery
現在の資料版に対応する解析と同じ版だけを配信する。差し替え、別案件の版、下書きは拒否。廃止済みでも当時適用された版は参照可。既存の管理者APIは権限を維持し、DB変更なし。切り戻しは画面とAPIの旧版へ戻す。

### Validation
隔離DBで新版公開と旧版廃止、権限外と不正な指定を検証。型検査、ブラウザで画面遷移とエラーを確認する。

### Review
隔離Dockerで215件成功、2件スキップ。Next.js本番ビルド成功。テスト用FastAPIとブラウザでSYN-001のPDFサイズと表示先ページ1、4、5、7を照合。Bruno CLIは未導入のため追加リクエストは未実行。

## Synthetic Criterion labels
- [x] 既存API・Workerに反映。ポート3000のAPI応答とコードの一致を確認。公開済み1件と下書き4件を維持。反映後のWorkerでラベルなしSYN-001・002の6件が一致、余分0、欠落0。
- [x] ラベルとIDのない20件も作成し、短文・長文の実モデル出力を検証。
- [x] Easy版20件に Criterion: を追加し、IDに依存せず本文を抽出する。
- [x] 60件の原文とページ、IDなし、タイムアウト、ラベルなしの回帰を確認。

### Review
ローカル qwen2.5:7b と隔離コンテナで unlabelled 20件を評価。候補62件から本文・ページ一致60件、余分0、欠落0。SYN-001 と SYN-002 は調整にも使用。Easy版は全20件の自動テストとSYN-001実モデルで照合。Backend 214件成功・2件スキップ。候補分類経路の必要書類・OR分岐は空欄で人が補う。既存環境への反映なし。

## Synthetic PDF difficulty levels
- [x] 既存20件を維持し、同じ内容で5項目を明記した易しいPDFを別に生成。
- [x] Synthetic の表紙ラベルを優先し、モデル失敗時にも基本項目を保持。
- [x] 20件の正解照合、失敗時の下書き、既存Policyテストを確認。

### Review
Easy版の表紙100項目一致。SYN-002 は隔離Dockerで qwen2.5:7b を使用し5項目一致、基準候補2件。基準の分割は評価対象外。Backend 206件成功、2件スキップ。既存環境は変更なし。

その後、既存環境のAPIとWorkerに反映。下書き4件を維持し、ポート3000でAPIの正常応答を確認。WorkerでEasy版の100項目が一致。SYN-002 の実モデル再検証でも5項目一致、基準候補は4件で前回と差があった。

## Optional Service type ExecPlan
- [x] Policy の編集・保存・公開と通常抽出・長文分類の経路を確認。
- [x] 9分類の選択と解除、既存値の維持、空文字での保存を実装。Service codes は必須のまま維持。
- [x] 既存の推論で候補を取得。未確定時は空欄。隔離DBでの公開テストと画面テストで確認。

### Review
Policy と telemetry の pytest 59件、TypeScript、モックAPIでの Playwright、git diff --check が成功。実モデルでの再抽出は未実施。

## Policy Criterion MVP ExecPlan

### Purpose and Progress
- [x] 既存の LCD 抽出と公開用定義を確認。人による選択前の候補と公開用の基準を区別する。
- [x] 公開資料・CMS・長文を全ページ走査し、出典のある候補を分類する。分類失敗や予算超過を未分類として残す。
- [x] 進捗とレビュー UI を接続し、原文確認、選択・修正、保存、確認後の公開を検証する。
- [x] 200ページの合成PDF、L34220の実モデル、回帰テストで結果を確認する。

### Plan, Decisions and Recovery
services/policies の候補抽出と分類を分離し、DB の既存 draft JSON に結果を保持する。短い合成資料の従来経路を維持。公開定義は既存の上限12基準・24経路を守る。分類中は進捗イベントを記録する。検証は一時DBで行い、既存の公開データは変更しない。未選択の候補を保存時に除外することを明示する。切り戻し時も下書きの再確認が必要。

### Validation
backend の pytest、frontend の型検査・ブラウザ試験、ローカルの Ollama と合成 PDF で原文一致、最終ページ、分類不能時、未確認公開の拒否を確認する。

### Review
2026-12-14 Docker 204件成功、Copilot 実モデル試験1件スキップ。型検査・本番ビルド・ブラウザ2試験成功。合成200ページの199件を模擬分類し、途中失敗を保持。隔離環境の実モデルでも疎な200ページの末尾まで確認。CMS 10件は指定語句28/28、引用502/502一致。臨床的網羅性と分類精度は未評価。

承認された既存環境に反映。L34220 は133秒、2バッチ、40件すべて引用一致、未分類0。実ブラウザで合字を含む red flags 検索、C24 の9ページの強調表示、公開不可を確認した。下書き revision 24 のまま。保存・公開のテストは隔離環境のみ。

## Policy 抽出待ち時間の延長 ExecPlan

- [x] API の開始時刻計算と画面の残り時間に影響することを確認。
- [x] 抽出のみ600秒×2、Lease 25分に変更。API と画面で制限時間を共有する。
- [x] 対象テスト、全体テスト後に API と Worker を更新し、対象の下書きだけを再試行する。

既存モデル、他の推論、監査は維持する。Phoenix の所要時間と PDF 原文に対する提案内容を確認する。公開は行わない。切り戻す場合は処理完了後に旧 API と Worker イメージへ戻す。

### Decision Log
600秒設定で197秒後に応答したが検証に失敗。同じPDFで終了理由 length、1,100トークン、json_invalid を確認したため、承認に基づき方針抽出だけ2,560トークンに拡張する。

### Review
Docker 187件成功、実モデルの Copilot と追加 Medicare PDF の2件はスキップ。フロントの型検査、ビルド、ポート3000でのモック進捗テスト成功。API・Worker・画面に反映。2,560トークン設定では約386秒・1,830トークンで正常終了し JSON 検証に成功。引用照合は失敗し下書きに18ページ、基準0件。読み取り専用の再現で7件中マスク3件、表記差の可能性2件、その他の不一致2件。原文照合は変更せず、未公開。

## Backend 配置整理 ExecPlan

### Purpose and Progress
変更先を機能から探せるようにする。外部 API、DB 定義、データ参照先、既存の Phoenix 作業を維持する。
- [x] 2026-12-14 変更前の OpenAPI、PostgreSQL 定義、標準パスを /tmp/policylens-layout2.json に記録。188 passed, 1 skipped。
- [x] backend/app の起動処理以外を機能別パッケージに移し、テストと利用箇所を更新した。
- [x] 変更前との比較、全テスト、CLI と資料の確認を完了した。

### Context, Plan and Interfaces
main.py と worker.py を起動用に維持。DB と認証モデルを database に集約し、Alembic に登録。機能ごとの services、agents、libs、integrations、observability を利用し、旧 workflow と api_presenters の参照を置換。管理 CLI は app.cli.policy_seed と app.observability.resource_monitor に移行する。

### Validation and Recovery
backend で python -m pytest -q と各 CLI の --help を実行し、変更前と同じテスト結果、app.openapi() と Base.metadata の一致を確認する。失敗時は該当モジュールの依存とパスを確認し個別に再試験する。

### Decision Log and Review
2026-12-14 画面の案内とブラウザ試験の参照を維持するため FHIR サンプルは元の場所に残した。

統合検証ではネットワークを切った既存 Docker イメージにローカル依存を読み取り専用で追加し、変更前後とも188件成功、実モデル1件スキップ、TestClient 非推奨警告1件。OpenAPI 全31パス、PostgreSQL 向け11テーブルとインデックスの生成 SQL、標準パスが一致。SQLite で Alembic head、全100モジュールの import、3つの CLI の --help、資料リンク、運用シェル構文、git diff --check を確認。実 PostgreSQL 接続は未検証。

## Phoenix Phase 4 ExecPlan

### Progress
- [x] Ollama は別コンテナで稼働。ホストの Docker CLI で CPU とメモリを観測できることを確認。
- [x] 応答から入力・出力速度を計算し、独立したリソース計測と同じ Phoenix で確認できるようにする。
- [x] 不正値、タイムアウト、実コンテナの統計、合成入力、既存テストを確認する。

### Plan and decisions
Docker ソケットをアプリに付与せず、ホストの任意起動コマンドから数値だけを送信する。通常構成の変更や依存追加は不要。停止は Ctrl+C。異なるリクエストが並行する場合は時刻だけで負荷を帰属させない。

### Review
2026-12-14 対象21件成功。Docker 全体186件成功、任意の Medicare PDF と Copilot 実モデル試験はスキップ。隔離 Phoenix にリソース14件、短い合成入力の qwen2.5:7b 実測値（入力15.81、出力4.61 tokens/s）が保存された。元の PDF は未実行。監視は検証後に終了。

## Phoenix Phase 3 ExecPlan

### Progress
- [x] Worker の案件分析、索引、API の方針検索、埋め込みの経路を特定。
- [x] 既存のローカル送信設定を共有し、工程別に親子関係と失敗を記録する。
- [x] 合成データで失敗、再試行、検索経路、非機密属性だけが届くことを検証する。

### Plan of Work and Decision Log
進行中の機能分割を保持し、telemetry.py の許可リストを拡張する。案件 ID、検索語、ベクトル、判定結果は記録しない。API と worker は送信先の設定を外すと通常動作に戻る。

### Validation
backend で pytest の対象テストと全体を実行。Compose 構成と隔離 Phoenix の親子関係を確認する。

### Review
2026-12-14 対象13件と関連24件が成功。隔離 Phoenix で案件、索引、検索、埋め込みの成功・失敗を確認し、テスト用識別子と指紋は属性から検出されなかった。Docker は分割後の evals もマウントして173件成功。任意の Medicare PDF と実 Ollama が必要な2件はスキップ。通常環境は再起動していない。

## Backend 機能分割 ExecPlan

### Purpose and Context
backend/app の API・案件処理・分析を個別に変更できるようにする。既存の HTTP 契約、DB、監査、推論順序、起動方法を維持する。

### Progress
- [x] 2026-12-14 変更前の OpenAPI（API 定義）と pytest を記録。
- [x] 機能別に移動し、既存の利用箇所と資料を更新した。
- [x] OpenAPI 一致、全テスト、起動モジュールを確認した。

### Plan of Work and Interfaces
main.py は routers の登録、workflow.py は services/cases と information_requests の公開窓口、analysis.py は services/analysis の呼び出しを担う。Policy 処理は services/policies、表示は presenters、ジョブ管理は workers に移す。app.main:app と python -m app.worker を維持する。

### Concrete Steps and Validation
backend で .venv/bin/python -m pytest -q を実行。変更前に app.main の app.openapi() を JSON 保存した /tmp/policylens-before.json と再生成結果を比較する。OCR を含む試験は Tesseract 入りの既存 Docker イメージでも確認する。

### Discoveries and Decision Log
2026-12-14 ローカルは Tesseract がなく 166 passed, 3 failed, 1 skipped。Phoenix 対応の未コミット差分を保持し、新規依存を導入しない。

### Recovery and Review
失敗時は対象機能の import とテストのモック先を確認し、該当テストから再実行する。既存作業を含む一括リセットは避ける。

2026-12-14 統合結果を追記。OpenAPI 全31パス・36操作が一致。worker と policy_seed の --help 成功。既存の policylens-api:local に作業中のコード・データとローカル Python 3.12 の site-packages を読み取り専用でマウントし、sys.path 末尾に追加してネットワークなしで pytest を実行。OCR と並行追加の計測試験を含め174件成功、実 Ollama の1件はスキップ。TestClient 非推奨警告1件。

## Phoenix による Policy 抽出の追跡 ExecPlan

### Progress

- [x] 監査ログと150秒×2回のリトライ経路を確認。
- [x] Worker にローカル限定の任意の計測を追加し、Compose と手順書を整備する。
- [x] 成功・タイムアウト・検証失敗・送信先停止で既存動作と機密情報の除外を確認する。

### Context and Plan of Work

backend/app/policy_extraction.py の取得済みジョブを親に、PDF、入力準備、model_client.py の各試行、検証、保存を子にする。OTLP HTTP はバックグラウンドで送信する。既存DBとAPIは変更しない。

### Decision Log / Surprises

共有クライアントのため Policy の親がある場合だけ計測する。本文、例外詳細、ファイル名を送らない。無効化は endpoint を外して worker を再起動する。

### Validation and Acceptance

backend で .venv/bin/python -m pytest -q を実行し、合成PDFの失敗時に同じトレースで2試行とdraft保存を確認する。Compose は通常時と観測時を確認する。

### Review

2026-12-14 に通常時と有効時の Compose を確認。内部ネットワークだけではホストから接続できず、Phoenix 専用ブリッジを追加して UI の HTTP 200 を確認した。合成 PDF と模擬 ReadTimeout で実際の Phoenix に同一トレースの7工程（2試行と下書き保存を含む）を確認。送信先停止時も同じテストに合格。ホストでは Tesseract がなく FAX 関連3件が失敗したが、OCR 入り Docker で168件成功、任意の Medicare PDF と実 Ollama が必要な2件はスキップ。既存環境のジョブは再実行していない。

## ポリシー抽出の進捗 ExecPlan

管理者が一覧・詳細で処理段階、経過、予測の有無、再試行、失敗理由を確認できるようにする。

### Progress

- [x] Ollama の150秒の応答待ちと自動再試行を確認。
- [x] backend/app の抽出イベントから段階と時刻を返し、frontend のポリシー画面で完了を通知する。
- [x] 隔離テスト、ビルド、模擬APIでの画面確認を実施。

### Review

隔離pytest 46件、型検査、Next.jsビルド、模擬APIのモバイル画面テスト、差分検査に合格。3000番に反映し、画面・API・DBの疎通と既存下書きの保持を確認。実モデルでの再抽出は未実施。

### Decisions and validation

DB構造と推論制限は維持する。成功実績が不足する場合は予測せず、試行の待機上限を明示する。backend でポリシー関連の pytest を実行し、frontend で Next.js をビルドして一覧・詳細の更新を確認する。処理中のレコードは変更しない。

## Copilot の質問時検索 ExecPlan
- [x] 既存の権限・回答形式・マスク・ローカル推論を確認。
- [x] Ollama Function Calling、現行版の診療記録とポリシーの質問時検索、出典検証、障害時の従来回答を実装。
- [x] 権限、他案件隔離、不正呼び出し、引用、実モデル、回帰を検証。DB変更なし。
### Review
隔離DBの全pytestで157件合格、2件スキップ（任意CMS資料と実モデル）。別途 LIVE_COPILOT=1 で Qwen2.5 7B と all-minilm を使用し、合成資料の6週間と2ページ目を確認。実モデル1件45.78秒、P95未測定。画面操作と実データは未検証。

## 申請内容による重複照合 ExecPlan
目的は手入力の外部番号なしで同一申請を一件として扱い、別患者の資料混在を防ぐこと。
### Progress
- [x] 受付経路と非同期 OCR、権限境界を調査。
- [x] backend/app の受付と解析完了時に同じ照合を行う。元の受付時刻、期限、資料、再送先を保持する。
- [x] 受付専用の候補確認と統合・別件処理、Provider フォームの更新。
- [x] 隔離 DB で pytest、フロント型検査、差分確認。結果を Review に記載する。
### Review
pytest 153件合格、任意の Medicare PDF がないため1件スキップ。合成FAXの実OCR、別件・統合・再送、SQLiteの移行・切り戻し・再移行、型検査、模擬APIのPlaywrightを確認。稼働DBは未変更。PostgreSQL並行負荷と実API接続の通し画面テストは未実施。
### Decisions
FAX の受付は OCR 待ちにしない。統合元は参照用に残し、キューから除く。別件判定を保存する。既存DBへの適用は行わず、移行前にバックアップし、復旧は同一時点のDBとアプリを使う。

## Policy PDF の審査基準抽出
- [x] 既存の下書き形式で原文に合致する OR 分岐と引用付き補足ページを抽出し、不確実な候補は空欄にする。
- [x] 医学的承認の分離を将来案として業務設計に記載する。現行権限は維持する。
- [x] 抽出の正常系・誤引用・従来形式を pytest で確認し、関連テストと差分を確認する。

### Review
隔離コンテナ内の pytest で抽出13件合格、バックエンド全体142件合格・1件スキップ。対象の git diff --check は問題なし。モデル応答は模擬し、実モデルの精度は未検証。

## AI分析の再実行 ExecPlan
受付・看護師・医師が現行版の失敗ジョブのみ再投入できる。新規ジョブ・資料版・閲覧権限は増やさない。期限と手動審査を維持する。
- [x] ジョブ状態を案件詳細に表示し、版・権限・進行状態の確認と監査を同一トランザクションで行う。
- [x] 失敗→再投入→完了、重複、権限、旧版、終了案件をAPIと画面で検証する。

### Review
pytest 139件、型検査、差分確認、英語PDF生成に合格。隔離環境で合成失敗ジョブの受付ボタン→202→queued→ワーカー完了→自動表示を確認。デモAPI再起動後、直近案件で3ロールの再実行可否を確認。既存案件の再投入やLLM障害の復旧は未実施。

## 受付用FAXの最小開示 ExecPlan
旧ページ取得を廃止する。受付・未確定・デモ明示有効・現行版・出典一致の条件で、検証済みのコードまたは緊急度だけをPNGで返す。識別子と曖昧な領域は拒否。停止はプレビュー設定を0に戻す。
- [x] OCR抽出元の記録、限定画像API、UI、説明を更新する。
- [x] 合成PDF、権限、旧URL、複数資料、ブラウザ、型検査と全pytestを検証し、対象差分だけコミット・pushする。

### Review
572184d。対象版99件、作業版125件のpytest、両方の型検査、Playwrightの限定表示・訂正・モバイル・ロール変更に合格。デモAPIとワーカーを再起動し旧経路廃止を確認。英語PDF 18ページを更新。OCR画像検証は合成データのみ。

## Case Copilot 案件概要 ExecPlan
既存の案件表示と同じ権限・マスクで、現在の案件を英日質問から確認する。DB移行や外部推論は不要。従来の期限一覧と根拠照会を維持する。
- [x] case_infoをAPI、履歴、画面の質問例に追加。個人識別子、旧版、他案件の混入を防ぐ。
- [x] 対象テスト、全pytest、型検査、隔離APIでの画面表示と履歴を確認。

### Review
pytest 124件合格、pnpm typecheck、git diff --check、node --check合格。検証APIとPlaywrightで看護師の案件概要、サービス名、マスク、未確定ポリシー、根拠と期限一覧を含む3意図の履歴を確認。既存デモAPIの入替は未実施。

## MedCPT 審査統合 ExecPlan
臨床根拠だけを6件から4件へ再順位付け。明示設定で有効化し、設定解除で戻す。権限、公開ポリシー、原本、既存デモは維持。
- [x] 評価コードを共通化し、障害時と順位・引用をテスト。
- [x] 合成案件で画面の根拠とAI下書きを検証し、判断と限界をADRに記録。

### Review
118 passed。合成MRIで引用、マスク済みPDF、AI下書きと承認制御を確認。実行条件と未検証範囲はADR 8を参照。

## 検索モデル比較 ExecPlan

目的は合成案件で根拠ページ検索の品質と負荷を比較すること。既定のOllamaとDBを維持し、環境変数を戻して復旧可能にする。
- [x] 1. ローカルモデル切替と索引分離を実装しテストする。
- [x] 2. 合成根拠と正解位置を拡充し検証する。
- [x] 3. 同じ候補で3モデルの検索精度を測る。
- [x] 4. 再順位付けの差分を測る。
- [x] 5. 精度、時間、メモリを記録し採用を判断する。

### Review
116 passed（既存のStarlette警告1件）。合成72問で全6構成を実測。詳細はdocs/retrieval-evaluation.md。検索順位を重視する次期候補はMedCPTと再順位付け。実環境の既定値は維持。

## AIによる追加資料依頼文の作成 ExecPlan

目的：選択した不足候補と該当する公開基準から1通の英文をプレビューする。ローカル推論のみ。臨床担当者が編集して明示承認するまで発行しない。
- [x] 1. 案件詳細の候補IDとPOST composeを追加し、権限・版・選択内容を生成前後に確認する。
- [x] 2. 現行のRAG結果と公開基準を使用し、モデル停止時は重複しない定型文に切り替える。画面で出典と生成状態を表示。
- [x] 3. pytest、ブラウザ、型検査、ビルドで不正選択・再生成・承認と実際の英文を検証し、手順書を更新する。

判断：選択だけでは推論せず、明示操作で生成。原文・個人識別子・自由記述を送らない。DB移行なし。生成停止時も通常の手動編集を利用できる。

### Review

pytest 107件、型検査・ビルド、依頼・回答・再審査、選択変更・競合・定型文への復帰を確認。隔離した合成案件のFastAPIと実機Ollamaをブラウザにつないで生成・編集・承認必須を確認。通常デモでは別デモのモデル稼働によりメモリ不足で再試行もtemplateとなり、AI出力を要求するテストは未通過。他デモの停止・設定変更なし。PDF全47ページの寸法と26・27ページの注釈を確認。

## 受付の抽出項目を直接編集する ExecPlan

- [x] 表示を一つに集約し、修正可能な項目だけ選択して開けるようにする。未入力・マスク・信頼度を区別し、既存の保存APIと権限を維持する。
- [x] 型検査、ビルド、ブラウザで複数編集、破棄、再試行、保存、FAXと他ロールを確認する。
- [x] 英語版の操作説明と画像を更新してPDFを検査する。

DB移行なし。問題時は表示コンポーネントを従来のフォームに戻せる。

### Review

型検査・本番ビルド、provider-portal、fax-preview、browser-smoke、information-requests 合格。単独取消、破棄、マスク、複数項目PATCH、保存失敗後の再試行と再読込を確認。共有ワーカーの処理待ちでFAXテストが時間切れとなり、待機上限を他の解析テストと合わせて単独で再確認した。PDF全47ページのA4確認と18・20ページの画像確認を実施。

## 照合理由と依頼プレビュー ExecPlan

目的は受付で不足の理由と次の作業を判断でき、臨床担当者が依頼候補の文面を作成前に読めること。閲覧・承認権限は維持する。
- [x] DB照合条件を案件詳細に反映し再解析時の古い警告を解消
- [x] 内部確認、事務不足、臨床資料を区別し、候補がない理由と文面を表示
- [x] API・ブラウザで権限、訂正、下書きと発行を検証し英語版手順を更新
既存APIへの追加のみ。問題時は表示変更を戻して既存の手動確認に切り替える。

### Review

pytest 98件、Bruno 14件、型検査・ビルド、FAX訂正と依頼回答のE2E合格。AI解析済み合成案件で臨床候補表示と受付・Provider非表示を確認。英語版PDF 47ページのA4検査と追加ページの表示を確認。デモプランは仮の値で送信前に内部確認が必要。

## 追加資料依頼（2026-12-13）ExecPlan

目的は受付下書きを任意にし、臨床承認を維持して同一案件で再審査すること。外部送信なし。既存の解析と公開済み要件から根拠付き候補を作り、内部エラーは依頼対象外とする。
- [x] 1. APIで臨床直接作成、確認必須、版競合と閲覧制御を検証。臨床下書きの識別列を追加。
- [x] 2. 候補生成と編集画面を接続。編集時は確認を解除。
- [x] 3. pytest、型検査、Bruno、ブラウザで受付経由と直接発行、回答後の再解析と期限維持を確認し文書に反映。
復旧時は発行を停止し、追加列を保持したまま閲覧制御を確認してから再開する。

### Review

0007 適用済み。pytest 86件、Bruno 14件（17 assertions）、型検査、ビルド、Playwright 依頼・FAX 合格。合成データで臨床直接発行と受付経由の再審査を確認。依頼文は既存解析とテンプレートから作成し、自由記述は人が確認する。

## 受付の複数項目修正（2026-12-13）ExecPlan

### Purpose / Context and Orientation

Overview の受付訂正でフィールド選択をなくし、現在値を見ながら変更分をまとめて保存する。権限と既存のPATCH契約は保持する。

### Progress

- [x] 受付に提供される値・マスクと保存時の制約を確認。
- [x] フォーム、表示説明、複数変更と保存失敗時のブラウザ試験を更新。
- [x] 実画面・型・ビルドの検証。

### Plan of Work / Interfaces and Dependencies

frontend の case-detail.tsx から case-actions.tsx へ案件詳細を渡す。編集した値のみを案件ごとに保持し、変更を1回のPATCHで送信する。受付の既存権限とマスクを保持。

### Concrete Steps / Validation and Acceptance

pnpm typecheck、PlaywrightでPortal・FAXの初期表示、複数変更、再読込、エラー時の再試行、非表示項目の保持、モバイル、他ロールを確認。pnpm build、差分確認。

### Surprises & Discoveries / Decision Log / Idempotence and Recovery

識別子は伏字、診療日は相対表示のため登録済みと示し、変更時のみ入力する方針を利用者が選択した。期限延長や空値での削除は不可。サーバーやDBへの変更なし。

### Review / Outcomes & Retrospective

2026-12-13 pnpm typecheck、pnpm build、provider-portal、fax-preview、information-requests、browser-smoke、git diff --check 成功。合成申請でマスク3項目を保持・置換し、保存後の再マスク、変更項目のみの一括PATCH、通信エラー時の入力保持、緊急化時の期限更新、390px表示を確認。英語マニュアルの18〜19ページの手順と画像3点を差し替え、全44ページのA4生成と該当2ページの表示を確認。権限・API変更、コミットなし。

## PDFから公開版の検索用ベクトルを作成（2026-12-13）ExecPlan

### Purpose / Context and Orientation

原本PDFから下書きを抽出し、管理者が確認した公開版の本文だけを永続化して検索に使う。患者資料は案件別に扱う。現行ツリーのライブラリ機能を含め、別件のFAXプレビュー・追加資料依頼は対象から分離する。

### Progress

- [x] 公開、審査、現在のDB・モデル・履歴の調査。
- [x] 版ごとの索引、登録、再試行、検索経路、画面、テストと運用資料を実装。
- [x] 単体・DB・実モデル・ブラウザ、独立した対象差分の検証とpush確認。

### Plan of Work / Interfaces and Dependencies

既存のAlembic、pgvectorとOllamaを使う。起動時の正解データ自動登録を外す。公開版のPDFページを分割し、版・モデル・分割方式別にワーカーで保存。既存公開版も対象。審査では指定ページに限定して検索し検索語だけベクトル化。未完成時は従来経路を維持。承認と退役は管理者が実行。

### Concrete Steps / Validation and Acceptance

pytest、Bruno、型検査、ビルド、Playwright。隔離DBにalembic upgrade head、合成PDFの抽出、確認・公開、索引再利用、ページと版の分離、失敗復旧、providerへの反映。作業中の他差分なしで検証しgit diff --cached --check、リモート照合。

### Surprises & Discoveries / Decision Log / Idempotence and Recovery

別作業の0004は既存ローカルDBに適用済み。履歴を書き換えず0003から分岐しローカルで合流。既存の公開・退役・案件記録を維持する加算移行とし、旧アプリへの切戻しは追加列・表を残して行える。テスト専用DBで事前確認する。

### Review / Outcomes & Retrospective

2026-12-13 作業ツリー74件、独立差分60件、実PostgreSQLの版・ページ別検索、SQLiteとPostgreSQLの新規移行、Brunoの権限・下書き、Playwrightの管理者・申請者、型検査・本番ビルド成功。隔離DBで白内障PDFから実機で3基準を抽出。ページ内の書類名が別基準に付いたため引用文と再照合して回帰試験追加。人の確認を模したテスト用の補完・公開から審査まで確認。デモ環境で20公開版・58文章・384次元の索引、重複ロードによる失敗後の再解析、腰椎MRI案件の indexed・2呼出・3基準met を確認。別環境との7Bモデルのメモリ競合は再発しうる。テスト下書きはデモに残し、業務判断・公開は行わない。別作業の0004とローカル合流0006は未追跡で維持。対象69ファイルを ceddd64 でコミットし origin/codex/policylens と一致。

## Provider の必要書類案内（2026-12-13）ExecPlan

### Purpose / Context and Orientation

Request formでPlan IDとService codeを入力すると、適用ポリシーに設定された資料の種類と未選択分が分かるようにする。書類の内容は受付後に既存のワーカーが確認する。案内は受付、AI判断、正式な追加依頼を発生させない。

### Progress

- [x] 2026-12-13 受付・ポリシー検索と審査、未コミット変更を確認。
- [x] 2026-12-13 公開版の必要書類に限定した照会APIと権限・版選択・監査試験を追加。
- [x] 2026-12-13 PDFとの対応付け、未確認時の明示的な送信、入力変更時の再確認を実装。
- [x] 2026-12-13 実ブラウザと回帰テスト。追加資料の回答・再分析・医師の決裁まで確認。
- [x] 2026-12-13 資料更新、対象差分の独立検証、commitとpushを確認。

### Plan of Work / Interfaces and Dependencies

backend/app の policy_candidates を再利用しサーバー時刻で有効版を選択。照会は2項目のみでケース作成やAI呼出しなし。frontend/components/organisms/intake.tsx のフォームだけに追加し、同じPDFの複数用途を許可する。対応付けは画面内の申告に限定し既存の添付データを送る。

### Concrete Steps / Validation and Acceptance

backend で python -m pytest -q tests/test_api.py、全テスト、Bruno、frontend で pnpm typecheck、pnpm build、node tests/provider-portal.mjs と新規試験を実行。DEMO-HEALTH / SYN-SVC-001 の2種類、未設定・複数候補・通信失敗、警告後の送信、期限、キュー、他チャネルと資料依頼の回帰を合成データで確認。git diff --cached --check と追跡先を確認する。

### Surprises & Discoveries / Decision Log / Idempotence and Recovery

2026-12-13 作業ツリーには公開版DBと正式依頼の未コミット実装あり。リポジトリの同梱版と両方で検証する。照会は安全に再試行でき、照会不可でも送信できる。DB移行不要。切り戻しは旧画面とAPIに戻せばよい。

### Review / Outcomes & Retrospective

2026-12-13 作業ツリーでバックエンド70件、Bruno 4リクエスト・8アサーション、型検査、本番ビルドが成功。実ブラウザで未選択時の確認・取消、期限、1ファイルの複数指定、入力変更、390px表示、照会失敗時の受付、既存チャネル、追加資料の依頼・回答と再審査を確認。英語版マニュアルの10〜11ページをローカル更新。コミット対象だけの別ディレクトリでバックエンド40件と型検査が成功。合成PDFでテストモデルの根拠が欠けると unclear / manual_review になることを両環境で確認。実機の7BモデルはDockerのメモリ不足で生成できず、添付案件は Needs review に残った。実モデルでの生成成功は未確認。対象15ファイルのみ c0d9a0b でコミットし、origin/codex/policylens と一致。作業中の他機能・マニュアル一式はコミット対象外。

## FHIR R4 / Da Vinci PAS 申請の取込（2026-12-13）ExecPlan

### Purpose / Context and Orientation

電子カルテ相当の合成申請を既存の受付権限で受け、通常の案件として審査できるようにする。dataset/pa_requests/fhir.py は R4 collection、backend/app/workflow.py は提供者と受付番号で案件を照合する。既存の作業中の変更は分離する。

### Progress

- [x] 2026-12-13 受付、合成Bundle、権限、再送条件を確認。
- [x] 2026-12-13 R4の単一サービス、参照整合性、添付、受付応答と誤投入防止を実装。
- [x] 2026-12-13 入力画面と合成例、操作手順と設計を更新。
- [x] 2026-12-13 API・ブラウザ・回帰とコミット対象単独で検証し、対象だけをcommit、push。

### Plan of Work / Interfaces and Dependencies

backend/app/fhir.py で外部取得なしに解決し、main.py の Claim/$submit から workflow.intake_json を fhir チャネルで呼ぶ。ClaimResponse は受付のみ。frontend/components/organisms/intake.tsx でファイルと貼り付けを扱う。既存のPydantic、DB、ジョブを使用する。

### Concrete Steps / Validation and Acceptance

backend で python -m pytest -q tests/test_api.py、全体のpytest、Bruno、frontend で pnpm typecheck、pnpm build、node tests/fhir.mjs。合成申請の表示、追跡、同一再送、他Provider拒否、不正参照・形式で案件なしを確認する。git diff --cached --check と追跡先の確認を行う。

### Surprises & Discoveries / Decision Log / Idempotence and Recovery

Portalは未知の項目を無視するためresourceTypeの誤送信を拒否する。2026-12-13 既存の再送制御とデモ認証を維持。外部URLのみのPDFは取込を中止しインライン化して再試行。移行なしで切り戻せる。実環境やPAS全体の適合認証は範囲外。

### Review / Outcomes & Retrospective

2026-12-13 合成申請2,500件を検証用に変換し、うち相対パスのPDF 2,431件は検証側で埋め込んだ。重複250組の共通項目とPDFハッシュが一致。作業ツリーのpytest全69件、Bruno 4件、型チェック、実ブラウザのFHIR・Provider・既存スモーク・FAXが成功。合成方針20版と評価200件を確認。追跡対象のみの隔離環境でpytest全39件、型とWebpack本番ビルド成功。共有node_modulesが検証ディレクトリ外でstandalone出力に27件の警告あり。未登録のローカル英語版は11ページに実画面を追加し、A4全43ページとリンク52件を検査。FHIR変更18ファイルをf8d6ef2としてpushしorigin/codex/policylensと照合済み。

## Providerの申請フォーム（2026-12-13）

### 目的・範囲

Providerは画面入力とPDF添付から既存のポータル受付APIへ申請する。所属先は現在の認証情報から確定し、受付権限とFAXの既存操作を維持する。JSONの取込はデモ・連携試験用に残す。

### 完了条件と検証

- [x] Providerの入口と入力フォームを実装し、入力値、診断コード、添付の検証と送信を確認する。
- [x] 実デモで合成データの登録、追跡、ロール境界、JSON・FAX回帰、モバイル幅と型・ビルドを確認する。
- [x] 英語版マニュアルの案内を実画面に合わせ、以前からの未コミット作業と今回の変更を分離する。
- [x] 今回の変更だけで成立することを検証し、承認されたコミットと現在の追跡ブランチへのpushを確認する。

### Review

2026-12-13　Providerの通常・迅速申請、任意項目なし、診断コードとPDF検証、添付の復元、390px表示、同内容JSON再送の重複防止、別Providerからの閲覧拒否を確認。既存のfax-preview.mjs、browser-smoke.mjs、pnpm typecheck、pnpm build、git diff --cached --checkに合格。コミット対象だけの書き出しでも型・Webpackビルドと専用SQLite上での実ブラウザ試験に合格。分離環境は既存node_modulesを参照したため単独配布用ファイルの追跡に警告があり、通常環境の本番ビルドは正常。フォーム・入口・Playwright試験・frontend READMEのみを4788feeとしてpushし、origin/codex/policylensの先頭と一致。未登録だったマニュアルはローカルで9・10・15・41ページを更新し、全42ページ・リンク51件と図中番号を検査した。

## 追加情報依頼・回答・再審査（2026-12-13）ExecPlan

### Purpose / Context

既存の案件概要から依頼内容と回答期限を確認し、割当ProviderへPolicyLens内で発行する。回答・追送の後は同じ案件の最新版を再分析し、担当者が再審査する。外部通知や自動決裁は行わない。

### Progress

- [x] Alembic 0004、案件別の依頼履歴、発行・回答API、監査、競合防止を実装し、ロールと版を検証する。
- [x] 受付・臨床担当・Providerの画面、受信一覧、回答履歴をつなぎ、型と本番ビルドを確認する。
- [x] 専用デモで合成案件を使い、依頼、回答、再分析、再審査、期限維持、アクセス境界を確認する。
- [x] API仕様・テスト・ローカルmemoryを更新し、検証結果と制限を記録する。

### Plan of Work / Validation

backend/app で案件をロックし、依頼は案件・文書版単位で一意にする。回答の保存、PDF追加、版更新と再分析ジョブを同時に確定する。pended_info の間は旧ジョブや決裁が状態を変更できない。Providerには割当済みの正式依頼だけを返す。個人識別子のマスクを適用し監査に本文を残さない。

frontend では既存の案件一覧とOverview、Historyに統合する。pytest、pnpm typecheck、pnpm build、Playwrightを実行する。DBは専用デモでのみ既存データを維持してupgradeする。切り戻し時は依頼履歴を保持して旧アプリへ戻し、未回答案件を先に解消する。downgradeは依頼履歴を削除するため実データには行わない。

### Surprises & Discoveries / Decision Log

利用者確認済み。受付が下書きを保存し、看護師か医師が内容を確認して発行する。回答期限は決裁期限と独立し、自動否認しない。

### Outcomes & Retrospective / Review

2026-12-13　空のテストDBと確認用デモのPostgreSQLで0004を適用。pytestは65件合格、任意のMedicare PDFセットが必要な1件はスキップ。Brunoは13件・15アサーション合格。pnpm typecheck、pnpm build、git diff --check合格。既存のFAXとポータルの回帰テストに合格した。既存案件は読み取りのみで受付のRequest information表示と直接発行不可を確認。

Playwrightで合成案件の受付保存、看護師の署名、Provider受信箱、PDFと回答、履歴、ワーカー再分析、医師の第2版決裁を確認。撮影時に一度先行ジョブ待ちで65秒を超えたが、DBで旧版の無効化と新版完了を確認し、待機上限を調整した再実行でも完走。テスト用プランは該当方針なしで人の審査に回す構成。モデル推論による判定精度は検証範囲外。本文のみの回答と医師による発行はAPIで検証。英語版PDFの11・18・23ページを目視し、全42ページ、画面58枚、リンク51件、手順119件を確認。ローカルmemoryを更新し、共通化対象はなし。

## 受付確認と追加情報依頼の分離（2026-12-13）ExecPlan

### Purpose / Context

申請側へ方針の特定やOCR未確認項目の提出を求めないように、案件概要で内部確認と追加依頼を分離する。

### Progress

- [x] APIで受付確認・提供者向け依頼を分類し、提供者へ内部項目を返さないことをテストする。
- [x] Overviewで該当する欄だけを表示し、訂正と追送後に再判定する。
- [x] 専用デモでロール・資料有無・訂正後の挙動を確認し、操作資料と検証結果を更新する。

### Plan of Work / Validation

backend/app/api_presenters.py に分類を集約し、案件詳細画面で表示する。既存DBの版や審査結果を変更せず、専用デモで合成申請を作成する。pytest、pnpm typecheck、Playwrightで検証する。

### Surprises & Discoveries / Decision Log

資料が存在してもOCR失敗時にはattachmentsが不足扱いになる。実際の資料有無を確認する。依頼の送信は行わない。

### Outcomes & Retrospective / Review

2026-12-13　未提出の添付だけを依頼候補に限定。受付項目と適用ポリシーの内部確認を分離し、ProviderのAPI応答も制限した。既存案件の確認は読み取りのみ。受付の確認項目2件とFAXプレビュー、Providerの内部項目非表示、両ロールの下書き非表示を確認した。

API 9件合格。バックエンド全体60件合格、任意のMedicare PDFが必要な1件はスキップ。pnpm typecheck、pnpm build、git diff --check合格。ホスト容量不足で初回ビルドとブラウザ検証が中断。許可済みのTrivyキャッシュ2ファイル削除とDocker再起動後、専用デモでfax-preview.mjsとbrowser-smoke.mjsが合格。合成FAXで訂正と再読込、ロール切替を確認。ポータルの資料未提出時だけ下書きに添付を表示し、追送後の消去を確認した。英語マニュアル11・16ページとAPI仕様を更新し、メモリ上でPDF全40ページの描画、内部リンク49件、画面54枚、手順111件を検査した。

## FAX受付プレビューと訂正（2026-12-13）ExecPlan

### Purpose / Context

受付担当者が未確定案件でFAXと抽出結果を照合し、Overviewから訂正できるようにする。既存の医師専用原本取得APIは維持。受付用の閲覧と拒否は監査する。

### Progress

- [x] 案件・文書種別・ロールを確認する閲覧APIを作成し、権限と監査をAPI試験で確認する。
- [x] 左にFAXのページ切替・拡縮、右に抽出結果と訂正欄を配置する。未特定と処理中を区別する。
- [x] 分離環境で合成FAXを使い、表示・訂正・画面幅・ロール変更を検証する。
- [x] API仕様と操作資料を更新し、検証結果を記録する。

### Plan of Work / Validation

backend/app で既存の原本とPopplerを利用し、frontend/components/organisms の案件画面から参照する。backend で python -m pytest -q、frontend で pnpm typecheck とPlaywrightを実施。既存のDBと申請は変更せず、テストは分離したDBで再実行する。

### Surprises & Discoveries / Decision Log

依頼者の指定で動作確認用に全ページを表示。未マスクのため、合成デモで明示的に有効化した未確定案件のFAXに限定。既存ファイルの作業差分を保つ。

### Outcomes & Retrospective / Review

2026-12-13　新規API試験7件に合格。全体は58件合格、任意のMedicare PDFセットを使う1件はスキップ。pnpm typecheck、標準のpnpm build、git diff --checkに合格。作業用コピーのWebpackビルドは停止し標準手順で再検証。Playwrightで2ページの合成FAX、複数文書切替、拡縮、訂正保存と再読み込み、390pxと1440px、看護師への切替を確認。監査13件。英語版マニュアル16ページ更新後、40ページ・リンク49件を再検査した。既存環境は変更せず、検証用UIポート33281とAPIポート33282を使用。受付プレビューはデモ専用のため本番環境では使用しない。

## 英語版操作マニュアル ExecPlan（2026-12-13）

### Purpose / Context

全5ロールが実画面と照合しながら操作できるA4縦の英語版を docs/PolicyLens_User_Manual_EN.pdf に出力する。frontend/tests の手順と合成資料を使い、既存案件を変更しない。

### Progress

- [x] 専用Composeプロジェクトで新規DBとローカルモデルを確認。
- [x] 7アカウントで申請、訂正、審査、第二署名、管理の実画面と操作結果を確認し撮影。
- [x] docs/user-manual/ に原稿・画像と再生成手順を保存。
- [x] 全ページ・目次・印刷サイズ・画像・機密情報を検査。

### Plan of Work / Validation

ルートから .artifacts/manual-en/compose.manual.yaml を重ねた専用環境を起動し、Playwrightで画面表示を待ち docs/user-manual/screens/ に保存。再試行は既存の撮影用案件を選び、共有DBは扱わない。node docs/user-manual/build.cjs でChromiumから出力し、pdfinfo・pypdf・PDFium でA4と全ページの体裁を確認する。

### Surprises & Discoveries / Decision Log

同期スクリプトが存在しない。提示された規約に従う。WeasyPrintが未導入のため既存のChromiumを使う。Docker空きメモリが7Bモデルの必要量を下回ったため、審査例はtest_analysis.pyのStubClinicalModelに基づく合成入力で実ワーカー処理を実施し、誌面で明示。

### Outcomes & Retrospective / Review

2026-12-13　A4縦40ページ、実画面54枚、番号付き手順108件。初回の画像縮小と日本語のファイル選択表示を修正し、全40ページをレンダリングして目視確認。全章のリンク先・戻りリンク計49件、版面・見出し・ページ番号、機密情報パターンの検査で異常なし。実機での紙出力は未検証。専用コンテナは停止済み。専用DBは保持。構成メモに docs/user-manual/screens を追加。アーキテクチャ変更なし。共通 memory は存在せず更新対象なし。

## M21–28 ローカルの未検証項目（2026-12-13）ExecPlan

### Purpose / Context

課題PDFのp.3・5–7に従い、6638537の追跡ファイルとM20のm20b2実体を使って不足分を検証する。docs/milestones.md と docs/evidence/ に再現手順・数値・限界を追記する。各段階のローカル合格後、その段階の差分だけをコミットしてpushしリモート照合する。

### Progress

- [x] M21 200件・OCR・審査テストを含む臨床安全ゲート全体で失敗指定と通常を検証。 200件を2回完走。切断時の旧証跡混入も修正。12b0cd8 push照合済み。
- [x] M22 3ゲート、失敗による停止と同一イメージでの起動・疎通をローカルで確認。 3失敗と全合格、起動イメージ一致。54f56e9 push照合済み。
- [x] M23 隔離した実ワーカーでOCR障害時の2件の受付・失敗・期限を記録。 2件各4試行で失敗、期限維持。57e6c76 push照合済み。
- [x] M24 同一2件を再処理し順序・版・期限・失敗残数、復旧後の安全性を確認。 同じ2件を再投入し120.645秒で完了。200件再検証合格。3841382 push照合済み。
- [x] M25 受付負荷と、待機・抽出・分析・対話のP95、利用量を実測。 合成40件＋添付なし36件。087e985 push照合済み。
- [x] M26 追跡ファイルのみでREADMEをたどり、新規DBと既存モデルで再現。 新規DBと実モデル、113件合格＋省略分を別途確認、重複統合も確認。32f167c push照合済み。
- [x] M27 追加実測に沿って設計・リリース資料の記載と証跡を照合。 ADR 7件と各証跡の整合を確認。新ビルドは昇格不可。1306cc5 push照合済み。
- [x] M28 2問から医師役の判断・監査までブラウザで確認し、PDFの提出要件を照合。 2問・医師役の理由付き確定・監査1件・拒否・証跡リンク合格。5853296 push照合済み。

### Plan of Work / Validation

隔離した .artifacts 内で bash ops/check_release.sh の各ゲートを実行。専用DB・既存モデルのみを使い、機密を含まない集計値だけを保存する。意図した失敗は終了1かつBLOCK、通常は終了0かつPASSを要求。復旧・計測・デモは対象ID、件数と実測値が一致した場合のみローカル合格。各段階で git diff --cached --check と対象ファイルを検査する。

### Surprises & Discoveries / Decision Log

M21の失敗はコントロール単体、M23とM24の案件は別、M25の抽出時間は推定だったため実測で補う。実CI・実昇格は保留。M16は配布待ち、M29は別作業で採用未決定。並行編集は含めない。

### Outcomes & Retrospective / Review

2026-12-14。各段階のローカル確認後に8件を個別にpushし、全コミットが origin/codex/policylens に含まれることと先頭 5853296 を照合。実CI・実昇格は保留。M16は配布待ち。M29は別の作業中の提案。

M21で実評価の未完走とDocker切断を検知し、検査の証跡を実行別に分離した。M21〜M25の対象は6638537のm20b2。M26〜M28は087e985の検証ビルドを使用。新ビルドは構成とイメージIDが変わり、37種類90行はVEX未適用。専用ネットワークで検査スクリプトを実行した際のDB接続中断は復旧し、個別のアクセス・PHI試験20件が合格。セキュリティゲートとリリースは保留。

M26の任意のCMS試験は別途実資料で合格。M28は実ワーカーとChromiumで2問と医師役の判断、理由・版・引用を照合。並行編集は除外。専用サービスは停止し、結果とデータは保持した。アプリの構成変更なし。

## 終了状態・監査・演出・信頼度の整理 ExecPlan（2026-12-13）

```md
## Purpose and context

案件一覧と詳細で同じ終了状態を参照する。ログイン後の演出を標準CSSで表現する。ワーカーの解析と監査の境界を明示し、抽出値を採用する条件を一か所に置く。

## Progress

- [x] 2026-12-13 既存差分、フロントの利用箇所、監査項目と信頼度の条件を確認。
- [x] 監査項目と信頼度の境界テストを追加し、分離前後で確認。5件合格。
- [x] 終了状態の共有と Motion の除去、ロックファイル・技術メモの更新。オフライン同期と型検査も合格。
- [x] テスト、型検査、ビルド、ブラウザ検証、最終差分レビュー。

## Surprises & Discoveries

一般項目は0.82以上で採用し、期限短縮には0.85以上が必要。Motion を使うのは workbench.tsx の表示時のみ。

## Decision Log

2026-12-13 Codex。閾値は別々に命名し、監査の許可項目と独立した記録処理を保つ。詳細画面の最終判定チェックも維持する。既存の未コミット分に触れるため、今回の差分のみを確認しステージしない。

## Plan of Work and Validation

backend/app/worker.py のモデル監査を関数に分離し、backend/app/analysis.py と採用閾値を共有する。backend/tests/test_core.py に失敗時の監査と境界値の検証を追加し、backend で python -m pytest -q を実行する。依存は既存APIイメージを利用できる。

frontend/lib/presentation.ts で終了判定を共有し、frontend/components/organisms/ の queue.tsx と case-detail.tsx で使う。workbench.tsx の演出を frontend/app/globals.css へ移し、frontend で pnpm install --lockfile-only --offline --ignore-scripts、pnpm typecheck、pnpm build を行う。ローカル検証用APIと画面で node tests/browser-smoke.mjs を実行し、動きを減らす設定も確認する。既存DBには書き込まない。追加依存や移行は不要。再実行時も既存差分を保持し、戻す場合は今回の差分のみを反転する。

## Outcomes & Retrospective

終了状態5種の定義を共有し、通常時の180msの表示演出をCSS化。動きを減らす設定時はフェードも停止する。監査項目と信頼度の境界は維持した。旧データ互換処理は変更していない。

## Review

pytest 52件合格。Starlette 非推奨警告1件。pnpm のオフライン同期、型検査、ビルド、git diff --check が成功。ローカル一時DBで受付・一覧・詳細・ロール切替の画面試験に合格。Next.js の起動方法の警告を受け、Dockerfile と同じ配置で node .next/standalone/server.js も起動。合成データで終了5状態、未完了、最終判定あり、通常表示・動きを減らす表示を Playwright で確認。検証用サーバーは停止済み。

未コミット差分は終了状態の共有、CSSと依存整理、監査と閾値の変更に分類した。queue.tsx、presentation.ts、workbench.tsx、analysis.py、worker.py には受付や方針ライブラリ等の既存変更もあるため、コミット時は差分単位で選択する。ステージ・コミットなし。構成メモの Motion 記載を更新。ディレクトリ変更はなく共通メモリへの反映は不要。
```

## M20 承認済み11種類の反映（2026-12-13）

- [x] OpenVEXを更新し、既存26種類・2構成のID・パッケージ範囲を維持する。
- [x] イメージの組違い、別版、未判定、新規CVE、読取異常を含む単体検証と、専用DBで両構成のBLOCK・PASSを確認する。
- [x] M20の証跡を更新して関連差分だけをcommit・pushしリモート照合する。実CIは保留。

### Review

- OpenVEX v3の単体8件が合格。両構成でTrivy原本90行（37種類）を再照合し、判定後の保留0行を確認。Bandit、Gitleaks、ロックファイル、アクセス・個人情報（12件、14件）が合格。失敗指定は終了1、通常は終了0。
- 検証時とステージ済みの実装ファイルの一致と差分を確認。M20のみをコミットし、origin/codex/policylens の先頭が 6638537 に一致した。実CI・昇格は保留。詳細は docs/evidence/m20-security.md に記録。

## 受付と検索の重複を減らす ExecPlan（2026-12-13）

```md
## Purpose and context

JSON・FAX受付後に同じ案件リンクを表示し、検索順位と受付日時点の適用版を維持して余分な処理を省く。

## Progress

- [x] 2026-12-13 両受付APIが id を返すことと、検索・版決定の重複を確認。
- [x] 変更前の順位と版を記録し、受付通知を必須の id に統一。
- [x] BM25 の余分な単語検索を除き、解析での版決定を1回に集約。
- [x] 検索順位と版の比較、全体テスト、受付リンクと差分の確認。

## Surprises & Discoveries

PostgreSQL では単語検索とベクトル類似度を同じSQLで計算する。BM25 は単語頻度による別の検索方式で、類似度は引き続き必要。

## Decision Log

2026-12-13 Codex。既存のAPI応答とランキング方法は維持。文書からサービスコードを抽出する前に有効な版を決め、抽出後はその集合内で照合する。

## Plan of Work and Validation

frontend/components/organisms/intake.tsx と queue.tsx で id を文字列として渡す。frontend で ./node_modules/.bin/tsc --noEmit --incremental false を実行し、両経路で View case が受付IDを指すことを確認する。

backend/app/policy_search.py の検索方式別に必要なスコアだけ計算する。backend/app/analysis.py では既に選んだ版を再利用する。backend で python -m pytest -q を実行し、旧版のコードが復活せず、検索結果が変わらないことを確認する。ローカルの依存が不足する場合は既存APIイメージで app と tests を読み取り専用でマウントする。DB変更や追加依存はなく、再実行できる。戻すときは今回の差分だけを反転する。

## Outcomes & Retrospective

変更前後で検索順位16通りと適用版6通りが一致。PostgreSQL で BM25 の4クエリに含まれる全文検索は4回から0回になり、ベクトル計算は4回を維持。所要時間は未計測。API・DB・依存関係・構成の変更なし。

## Review

隔離した Docker で pytest 47件合格、Starlette の非推奨警告1件。TypeScript 型検査と git diff --check 合格。一時 SQLite を使い frontend で POLICYLENS_UI_URL=http://127.0.0.1:33189 node tests/browser-smoke.mjs が成功。別途 Playwright で合成 PDF のFAX受付から応答ID、通知、一覧、詳細画面の一致を確認し、テスト用のサーバーを停止。
```

## analyze_case の分割（2026-12-13）

- [x] 現在の作業ツリーで解析・プライバシー関連の14テストが通ることを確認。
- [x] 代替条件ごとの入力と添付なしの早期終了をテストで確認する。
- [x] 公開引数・戻り値・判定条件を維持し、文書処理、方針選択、モデル入力、結果確定を同じモジュールで分ける。
- [x] 関連テスト、バックエンド全体のテスト、差分を確認する。

### Review

既存の Docker イメージでネットワークを無効化し、現在の app と tests を読み取り専用で使用。分割前後の関連テストは各15件合格。手元の Medicare PDF も含めたバックエンド全体は45件合格、Starlette の非推奨警告1件。公開シグネチャと、合成データ10ケースの戻り値・スタブモデルへの入力の一致を確認。git diff --check 合格。API、DB、構成の変更なし。

## M20 VEX ExecPlan（2026-12-13）

### Purpose and context

既知の26種類の非該当判定をOpenVEXで保持し、追加調査11種類と区別する。VEXは配布物と脆弱性ごとの影響判定。ops/check_release.sh は元の検査JSONを残し、検証済みの配布物・パッケージ・CVEに完全一致した判定だけを参照する。

### Progress

- [x] m20b2の保存済み2レポートと現在の別作業を識別。
- [x] 26種類の根拠、11種類の調査状態を記録。照合条件を実装・単体検証。
- [x] 合成PDFの正常処理でXML関連の参照経路を確認し、11種類別に残る不確実性を残す。
- [x] 専用Compose環境でM20を検査。両版で終了1。
- [ ] 追加11件の影響判断のレビュー後に再検査。合格時だけ対象差分をcommit・push。

### Surprises & Discoveries

現行の方針管理用Composeは旧イメージと互換性がない。m20b2は674cbbbの構成で、現行版は別IDで個別検証する。

### Decision Log

通常の申請PDFで経路を観測できないことのみを理由に非該当を増やさない。オンラインCI・外部リリースは保留。ローカルの別作業を変更しない。

### Plan of Work and Validation

リポジトリ直下のopsにVEXと照合処理を追加し、python3 -m unittest discover -s ops -p test_vex.py で別ID・別パッケージ・未判定・異常なレポートの拒否を確認する。既存のDocker・Bandit・Trivy・Gitleaksを用い、専用タグと新しいDBで bash ops/check_release.sh security を実行する。m20b2は旧DB時点で90行中79行のみが対象。未解決があれば終了1を期待。再試行は別のComposeプロジェクトに分け、検証後は専用環境だけ停止する。

### Outcomes & Retrospective

### Review

m20b2とlibrary-20261213の2版を別々に評価。両版でTrivy 90行、非該当26種類79行、調査中11行、残りはCRITICAL 1件とHIGH 10件。7件のVEXテスト、アクセス・個人情報12件／14件、OCR各18項目合格。Debian公式情報で11件はopen。辞書とフォント設定への業務入力経路が見当たらないことを確認し非該当候補とした。上限でネットワーク新設に失敗したため、専用DBを再利用して再検査した。5つの検証ネットワークを保持、検証コンテナ停止。docs/evidence/m20-security.md と .artifacts/m20-vex/ に記録。合格条件未達のためcommit・pushなし。

## 既存デモへの方針ライブラリ反映（2026-12-13）

- [x] ローカルの稼働対象 policylens-drill-m02 を特定。画面33127、API38127、DB 0002_auth、案件57、資料11、解析56、判断2。処理中ジョブなし。
- [x] 旧API・画面に復旧タグを付与。旧ワーカーは旧APIとアプリコードが同一。新規タグでビルド、テスト42件成功。
- [x] 既存DBとOllamaを維持して 0003_policy_versions に更新。合成20件とCMS10件を投入し、API・ワーカー・画面を更新。
- [x] 33127でロール切替、管理者の案件アクセス拒否、看護師の管理API拒否、CMS原本表示と未確認時の公開抑止を確認。
- [x] 実モデルの入力長超過時だけマスク済みの入力を再分割。バッチで再送し、原文とページを保持する処理を反映。
- [x] 既存データ、公開状態、管理画面と審査画面を同一URLで照合。

### Review

既存の Compose プロジェクト policylens-drill-m02 で POLICYLENS_IMAGE_TAG=library-20261213、画面33127、API38127を使用。DBとOllamaは継続稼働。DBは0003_policy_versionsで案件57、資料11、解析56、判断2を維持。CMS10件は下書き、合成20件は公開。新規イメージのpytestは44件合格。実OllamaとPostgreSQLでCMS10件すべてが4件ずつ取得でき、単体検索時間は1.5〜22.7秒。Chromiumで看護師→管理者→看護師の切替、相互のアクセス制限、腰椎MRI原本の表示、Hybrid検索4件を確認。旧API・ワーカーには policylens-api:drill-before-library-2ef58f0、旧画面には policylens-frontend:drill-before-library-b147fc4 を保持。検証専用の33156は独立した一時DB。

## RAG方針管理 ExecPlan（2026-12-13）

### Purpose and context

System Admin が共通方針の原本を確認し、PDFを登録してAIの抽出案を修正し、確認した版だけを新しい解析に反映できるようにする。案件閲覧権限は付与しない。既存の評価20件とローカルのCMS原本10件を区別して扱う。対象は合成・公開方針に限定する。

### Progress

- [x] 2026-12-13 受付、権限、ワーカー、方針の読込経路を確認。
- [x] 2026-12-13 Alembicで1テーブル追加し、初期投入の再実行で変更済みの版が戻らないことを確認。
- [x] 2026-12-13 管理API、抽出、画面を実装。確認前の公開と権限外アクセスを拒否する。
- [x] 2026-12-13 検索を公開版に接続し、プランと受付日の選択、無効化、履歴の保持を確認。
- [x] 2026-12-13 テスト、画面検証と手順書、memoryの更新を完了。

### Plan of work and decisions

2026-12-13。既存FastAPIとSQLAlchemyを維持し、backend/app/models.py にPDF、ページ本文、審査条件、公開状態を持つ版を追加する。backend/app/policy_seed.py から初期投入し、ComposeのmigrateでローカルCMSを読み取り専用で参照。新サービスは増やさない。既存ワーカーがOllamaで下書き案を生成し、失敗時も手動入力を許す。backend/app/main.py で案件と管理を分離し /api/policies で一覧、PDF、登録、編集、公開、退役、検索と履歴を提供。frontend/components/organisms/workbench.tsx で管理者に専用画面を表示する。backend/app/analysis.py は解析時点の公開版を使い、同一方針は受付日に有効な最新の発効日を選ぶ。過去の解析は更新しない。

### Validation and recovery

backend で新規テストを先に行い python -m pytest -q を実行。隔離DBで python -m alembic upgrade head と python -m app.policy_seed を繰り返し、原本ありで30件、なしで20件を確認。frontend で pnpm typecheck と pnpm build、ローカルでSystem Adminの一覧・登録・権限分離を確認。既存デモDBに変更を加えず、旧版への復帰には該当版を再有効化する。データを保持したまま旧コードに戻せる追加変更とする。

### Surprises & Discoveries

CMS PDF はGit対象外。配布イメージに埋め込まずローカルファイルから初期化する。方針名とPDF本文の既存キャッシュは新規登録の反映に利用できない。

### Decision Log

2026-12-13。初期移行で従来利用中の合成20件を維持。CMSは原本を照合した上で下書きとして投入し、管理者の明示確認があって初めて案件に適用する。既存4ロールは変更せず、System Admin の案件アクセスをAPI側で拒否する。審査時のマスキングは既存の合成サービス名のみ例外とし、管理画面から入力された名称を例外に含めない。

### Outcomes & Retrospective

同じワーカーとDBに統合し、追加サービス・依存パッケージは不要。AIは基準の候補を提示する。適用地域、例外、完全性は人による確認が必要。共通memoryは存在せず、リポジトリ固有の構成と設計だけを更新。既存のデモDBに変更なし。

### Review

2026-12-13。隔離SQLiteとPostgreSQLで Alembic upgrade head と check、初期投入30件と再実行0件、CMS原本を外した起動は20件。PostgreSQLの全文検索とpgvectorの組合せを固定ベクトルで検証。pytest 42件合格。Brunoは看護師4件、管理者25件成功。再試行や公開操作等の条件付き4件は省略し、pytestで状態遷移を確認。pnpm typecheck、pnpm build、Compose構文、git diff --check 合格。Playwrightで既存審査と管理画面（幅375px含む）、ローカルOllamaで合成白内障の基準3件を原文照合。プレビュー http://127.0.0.1:33156/policies は一時DBで合成20件公開、CMS10件下書き、確認前は公開ボタン無効。今回のプレビュー専用コンテナは policylens-library-preview、停止時にプレビューDBは消える。

## M20 B案 / ExecPlan

### Purpose and context
Debianを維持し、HIGH・CRITICALを除外せず、修正版の適用と不要な実行時依存の削減でセキュリティゲートの合格を目指す。既存のM29差分と実行中のデモは作業対象外。

### Progress
- [x] 現行検査を保存。Next.js 16.4.6、sharp 0.35.6に更新。型検査合格、ロックの指摘ゼロ。
- [x] Debianの更新と実行時依存の整理。専用タグで両イメージをビルド。
- [x] 静的解析、イメージ2件、lockfile、秘密情報、PHI・権限の全検査と回帰確認。失敗時は検査別に原因と残件を記録。
- [ ] M20・回帰合格時のみ個別commit・pushしリモート照合。実CIは保留。

### Decision log and validation
公式の修正版だけを使用。例外や閾値変更を行わない。旧イメージと検証データを保持し、失敗時には新タグを昇格させない。検証は ops/check_release.sh security、pytest、型・ビルド、OCR・画面と実モデルで行う。

### Surprises & discoveries
画面イメージとlockfileの検査が同じファイルへ書き込まれ、APIでの検出後は後続検査が実行されなかった。各結果を保持し、Trivyのいずれかの終了値が非ゼロなら昇格を拒否する。Bashでの模擬単体テスト6通りと合成コントロール2通りの期待値を確認。実検査の合否は別途判定。

### Review
M20 は実検査で終了1。m20b2 は API 81件・画面9件・lock 0件、各イメージCRITICAL 1件。修正版記載なし。独立DBの起動を修正し、PHI・権限12件、全28件、OCR18項目、Chromiumと7B 4症例が合格。証跡は docs/evidence/m20-security.md と .artifacts/evidence/security/ に記録。未合格のため commit・push なし。

## UI renewal ExecPlan
### Purpose and context
Frontend only. Keep the FastAPI contract, demo roles and physician decisions. Make deadlines easier to scan and evidence easier to compare.
### Progress
- [x] Add UI dependencies with pnpm, verify login with WebGL and reduced-motion SVG fallback.
- [x] Verify queue filtering, sorting, case navigation and responsive review panels.
- [x] Run typecheck, production build and local browser checks.
### Decision Log
Use a compact top bar for one destination. Load Three only on sign-in. Use existing evidence preview and real case fields.
### Milestones and validation
In frontend, edit workbench and theme first, then queue and case-detail. Run pnpm typecheck and pnpm build with POLICYLENS_API_ORIGIN pointing to the local API. Start Next on loopback, verify login, queue and case at desktop and phone widths. Retry after fixes without resetting the database.
### Surprises & Discoveries
Existing local API uses port 38127. Preserve unrelated backend changes.
### Outcomes & Retrospective
### Review
pnpm typecheck, pnpm build, git diff --check and POLICYLENS_UI_URL=http://127.0.0.1:33127 pnpm browser:smoke passed. One synthetic case was created. Physician panel keyboard resize moved the divider by 64px. At 375px the body stayed at 375px. Skip link bottom was -6.5px before focus. WebGL-off hardware was not tested separately.

The API rejected 33128 (403), so local Next now serves the allowed port 33127 with the previous frontend container stopped. To roll back the preview, stop the local Next process on 33127 and run docker start policylens-drill-m02-frontend-1. No origin policy or API changes.

## M29 監視の導入案

- [x] 導入候補、実施順、合格条件を実装マイルストーンに追記し、既存の番号と進捗が維持されていることを確認する。
- [ ] 採用判断後、合成データでPhoenixのトレースとGrafanaの指標を確認し、機密情報の除外と監視停止時の業務継続を検証する。

## 既存の検証タスク

- [x] M02 全Composeと実モデル疎通を確認。通常コンテキストでの生成はM11で確認。
- [x] M04 実Tesseractのページと認識結果を確認。
- [x] M10 方針20件、条件外80通り、60基準のページ検索を確認。
- [x] M11 7Bの通常設定で充足・不足・矛盾・代替経路と引用を検証する。
- [x] M12 実モデルによる案件詳細、引用、原本、期限、履歴をChromiumで確認する。
- [x] M13 実分析案件に対して腰椎MRI・迅速期限の2問を確認する。
- [x] M14 再検証後、M15 拒否境界と実モデル入力を確認する。
- [ ] M16 配布シード入手後、修正と独立検証。
- [x] M17 全件評価、M18 検索比較、M19・21 ローカル合格を記録。
- [ ] M20 依存・ベースイメージの対応方針確定後に再検査。M22 実CIは保留。
- [x] M24 復旧・再検査、M25 小規模負荷、M26 起動、M27 設計資料を検証。
- [ ] M28 デモ・提出証跡の全要件照合。M16・20・実CIの証跡が未取得。
- [x] M28 部分検証。隔離DBの合成案件 REVIEW-80d9da5c にて live-review.mjs の2問に続き、医師役で理由付き判断を送信する一時テストを実行。送信前の判断なし、送信後の denied と decision 履歴を確認。臨床判断の検証は含まない。検証プロジェクト停止、origin と HEAD が 674cbbb で一致。
- [x] M07 ブラウザで依頼案、追送前後の案件と版を確認。
- [x] M23 OCR停止下の受付継続・滞留・期限順を実ワーカーで確認。
- [ ] M10以降は docs/milestones.md の未検証項目順に確認。合格ごとに個別commit・push。

- [ ] [実装マイルストーン](../../docs/milestones.md)を順に検証し、テスト合格ごとにコミット・pushの結果を記録する。
- [x] 初期機能と証跡収集コードを実装する。
- [x] OCR・モデル・Composeを組み合わせた通常経路を実行確認する。
- [ ] CI、復旧、品質、負荷、配布シードの証跡を集め、未検証項目を明示する。

## Review

- M17 faacf45・M18 db68ce8 各200件。M19 bc35e63・M21 d740cdc はローカル合格。M20 Trivy終了1、M22昇格不可。M24 64ee5da 復旧、M25 fcfd0da 負荷、M26 a4da675 新規DB・pytest28件・Chromium、M27 674cbbb ADRと資料のリンク・集計照合を個別push。
- 12GB設定反映後、通常の8,192トークンでM11 12基準・11引用合格（5951a87）、M12 Chromium実分析（98da48b）、M13 2問と49時間経過の模擬（d8d8869）、M14 署名と監査（519a507）、M15 6件の拒否記録（75ab5f1）を順次push。回帰25件合格。M16は配布待ち。M17抽出18/18、200件評価を開始。

- M11の診断用設定（7B、3,072トークン）で同一の合成Aが修正後に基準・引用とも3/3一致。追加の改行修正後は合成200件の正解引用559箇所が候補化可能、ローカル・Docker内とも回帰23件合格。モデルによる全件の選択精度とは別。通常設定の実行はDocker Desktopのメモリ変更待ち、M11未コミット。別作業のM29はステージしない。

- GitHub workflow権限を確認し、既存CIをfc04ee5までpush。M02 1c35cfb、M04 8303a28、M10 283e6c5は各テスト後にpush。詳細はdocs/milestones.md。M11の実モデルは7.75GiBのDockerで通常設定がメモリ不足。3,072トークン診断の初回1件で判定一致0/3、根拠文選択の変更を検証中。

- M29の計画を[実装マイルストーン](../../docs/milestones.md)に追加。既存行の削除・変更なし、M29の表の行は1件、git diff --check 合格。採用判断・導入・動作検証は未実施。

- M02 一時PostgreSQLとローカル画面・APIの疎通、バックエンド22件合格。M04 画像FAX2ページを画像化。全Compose・文字認識・実モデルは取得承認待ち。
- M07 Chromiumと関連14件合格後に8d9606b、M23は異なるFAX2件の各4回試行と期限維持を実測後にe7e07d5を個別push。CI設定はworkflow権限待ち。

- 合成方針20件、評価200件の整合、バックエンド22テスト、Next.jsビルドと型検証を確認した。
- キャッシュ済みPostgreSQLでAlembic、FAX/JSON受付、重複と72時間期限、検索ランキング契約を確認した。Chromiumで実APIの受付・案件画面・権限を確認した。
- 添付なしの小規模受付36件と、CI制御のローカル12組み合わせを確認した。実OCR、実モデル、全Compose、CI実行、復旧訓練、配布シードは未検証。

---

# PolicyLens 業務設計の文書化

- [x] 業務フロー、明示されたロール権限、ユーザーストーリー、2画面の設計をまとめる。
- [x] 課題要件・設計案・確認事項の区別を確認し、アーキテクチャ設計書と相互参照を追加する。

## Review

- 業務設計書に6件のユーザーストーリーと受け入れ条件、2画面、権限表、初期デモ、顧客確認事項を記録した。
- 業務設計書・アーキテクチャ設計書・リポジトリメモリの相対リンクと、期限・第二審査・権限表の記載を確認した。

---

# PolicyLens アーキテクチャ設計案

- [x] 課題要件と過去の評価コメントを確認し、設計への反映を整理する。
- [x] プロトタイプと本番構成、主要な技術候補、保守・拡張の境界を設計案に記載する。
- [x] 業務フロー、権限、AI品質、障害復旧の検証方法を課題要件と照合する。
- [x] ユーザーが選んだFastAPI＋別ワーカー＋PostgreSQLジョブとTesseractを反映する。
- [x] Next.js＋TypeScriptの採用と、PostgreSQL案・BM25案の比較で本番検索を選ぶ方針を反映する。
- [ ] AI処理方式・モデル実行環境・デプロイ範囲の選択を反映する。
- [ ] 検索比較を実装・計測した後に本番方式の判断を記録する。

## Review

- 課題原文、最終評価表の「Score card-latest」H3:H10、統合レポートp.25、現行のデータセット説明を照合した。
- アーキテクチャ案の相対リンク11件、7件のADR候補、構成図のMarkdown、主要要件とリポジトリメモリへの記載を確認した。
- ソフトウェアの実装、性能測定、CI実行、臨床レビューは設計案に含める検証項目であり、実測・実行は未実施。

---

# Move intake and historical fixtures to the shared 2,000-member cohort

- [x] Check source fields and fax capacity.
- [x] Point all three generators to the canonical cohort and regenerate their data.
- [x] Verify joins and pipeline outputs, then document the dataset folder.

## Review

- Rebuilt 300 final fax packets and 10 pilot packets, and passed Vision OCR for the pilot.
- Verified 5,000 PA submissions for 4,750 cases and 20,000 historical decisions. Both cover every member. Verified 35 PA-to-fax links and the final-path validators.
- Added the dataset index and retained the old cohort and generated files in the user cache for recovery.

---

# Generate Synthea member and clinical history

- [x] Install and verify an Apple Silicon Java 17 JDK.
- [x] Run Synthea for 2,000 synthetic members in CSV and FHIR R4.
- [x] Validate member IDs across both exports and verify linked clinical history.

## Review

- Verified Temurin 17.0.21.1 using java, javac, and java_home. Adoptium checksum verified.
- The Gradle wrapper timed out downloading Gradle. The checksum-verified official release JAR ran under Java 17.
- Generated 2,000 matching CSV and FHIR patient IDs. Verified 24,040 encounters, 21,639 conditions, 12,800 medications, and 30,078 procedures in each format.

---

# Complete the labelled evaluation dataset

- [x] Confirm the 200-case requirement and the existing 62-case baseline.
- [x] Generate 200 cases with stable labels, criteria, and verifiable attachment citations.
- [x] Check all labels and citations, preserve the baseline, and spot-check representative cases.

## Review

- Verified 200 cases, ten for each synthetic policy, and checked all available PDF citations against the referenced pages.
- Confirmed the previous 62 labels and 82 existing PDFs were preserved. Spot-checked alternate MRI coverage, contradictory findings, multiple missing requirements, and another episode's note.
- Confirmed the long MRI attachment has eight pages and valid citations on pages 1, 7, and 8. Clinical review and application-level evaluation remain unrun.

---

# Match the historical CSV to the decision schema

- [x] Confirm the minimum decision fields in the assignment.
- [x] Add criterion results, resolvable citations, AI recommendations, and denial reasons.
- [x] Verify all 20,000 regenerated rows and confirm the existing columns are preserved.

## Review

- Verified all seven required fields in 20,000 rows and resolved 60,000 citations.
- Confirmed the original 19 columns match the baseline and rejected invalid denial reasons, missing sources, and contradictory recommendations.

---

# Historical PA decisions

- [x] Identify and join the existing synthetic source data.
- [x] Generate and validate 20,000 historical decision rows.
- [x] Verify the standalone CSV and document regeneration.


## Review

- Verified 20,000 CSV rows, reference joins, decision roles, deadlines, and turnaround.
- Reproduced the CSV byte for byte with the same seed. All 20 synthetic policy versions are covered.

---

# Synthetic prior authorization requests

- [x] Join the local Synthea, policy, and fax inputs and record the generation assumptions.
- [x] Implement portal JSONL and FHIR R4 exports with deterministic intake scenarios.
- [x] Run a pilot and verify deadlines, duplicate links, and incomplete submissions.
- [x] Generate and independently check all 5,000 intake records and their attachments.

## Review

- Verified the 40-submission pilot in both formats and visually reviewed a generated clinical attachment.
- Generated and reread 2,500 portal payloads and 2,500 FHIR R4 bundles for 4,750 cases. The corpus includes 250 cross-channel retries, 125 missing-attachment cases, and 125 missing-diagnosis cases.
- Independently checked all source IDs, 20 policy links, both UTC deadline intervals, synthetic provider checksums, 4,607 clinical PDFs, and 18 linked fax packets.
- FHIR checks cover the required fixture fields and local reference graph. Official HL7 and payer-specific profile validation remain unrun.

---

# Long-form lumbar MRI policy

- [x] Create 10 substantive sections and place the decision criteria and documentation on separate pages.
- [x] Preserve the 19 short policies and verify the policy index and labelled cases.
- [x] Render representative pages and record whether application-level validation was possible.

## Review

- The lumbar MRI policy has 10 pages. The index links the coverage, alternate pathway, and documentation to the expected pages.
- The 19 other policy PDFs, all case attachments, and the evaluation labels matched their previous hashes. Six representative MRI policy pages were rendered and reviewed. Application-level RAG remains untested.

---

# Synthetic fax packets

- [x] Acquire the official November 2021 Synthea CSVs and validate the MTSamples input.
- [x] Implement deterministic source selection and image-only fax PDF generation.
- [x] Visually review all 20 pilot pages and verify 10 packets with Vision OCR.
- [x] Generate 300 packets and verify the PDFs, source joins, and manifest.

## Review

- Verified all 600 pages contain images and have no embedded text. The manifest matches 300 unique source notes and 300 unique Synthea encounters.
- Vision recognized the packet ID, intake specialty, and clinical note heading on all ten pilot packets. All ten PDFs were byte-for-byte identical to their counterparts in the full batch.
- Confirmed that an existing output directory is rejected and insufficient matches are reported by specialty before any output is written.
- The original Synthea provider specialty is General Practice throughout this sample. The manifest records encounter-reason routing for 247 packets. Clinical attachments use reviewed clinical vocabulary extracted from public source notes.

---

# Align synthetic coverage policies with the CMS LCD structure

- [x] Compare representative CMS PDFs with the existing synthetic policy.
- [x] Add service-specific coverage guidance, scope, limitations, and documentation sections to 20 policies.
- [x] Verify case labels, page citations, and the two new MRI cases.

## Review

- Verified all 20 two-page PDFs, 62 case attachments, and the expected citation text and page references.
- Rendered and reviewed both pages of the lumbar MRI policy. Application-level RAG testing remains pending.

---

# Synthetic coverage policies

- [x] Create one synthetic plan and one lumbar MRI policy with stable identifiers.
- [x] Verify the pilot PDF is readable and its criteria align with three labelled cases.
- [x] Extend the same format to 20 policies and 60 labelled cases.
- [x] Verify counts, identifiers, citations, and source PDF preservation.

## Review

- The pilot verified one lumbar MRI policy and three supporting PDFs.
- The full build verified the policy text and the clinical evidence in the generated PDFs.
- The independent check verified unique identifiers, policy links, recommendation totals, and evidence page references.
- Representative PDFs were rendered and reviewed. The application-level RAG integration remains untested.
