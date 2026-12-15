# PolicyLens の評価・品質表示・医師フィードバックをつなぐ実装計画

## Purpose / Big Picture

管理者が Operations で「候補版は安全条件を満たしたか、どの症例群で保留が増えたか」を確認できるようにする。医師は既存の署名画面で理由を分類し、専門家が確認した問題を新しい合成症例で再現して次の評価に使う。対象はローカルの合成データ。医師の最終決定権、二重署名、AIの推奨ロジックは維持する。

## Progress

- [x] 2026-12-15 既存の評価、署名、管理画面、リリースチェックを調査し計画案を作成。
- [x] 2026-12-15 M1 評価契約と比較を固定データで検証した。
- [x] 2026-12-15 M2 管理者が保存した評価の履歴と差分を確認できる。
- [x] 2026-12-15 M3 確定署名に基づく分類と集計を検証した。
- [x] 2026-12-15 M4 医師役による確認をテスト環境で再現し、合成例を再評価して結果を検証した。

## Surprises & Discoveries

backend/evals/final-20261215.md と backend/evals/issue-5-20261215.csv では修正後の推奨一致は186/200、承認再現率は22/36、誤保留14件のうち13件で正解引用が全件一致した。引用一致だけでは原因を確定できない。各版1試行で経路ログもないため、過去値は説明用に限定する。修正前の結果を含む同名系統のJSONを修正後の基準値にしない。

backend/app/services/cases/decision_rules.py の overrides_recommendation は解析なしでも真になり得る。医師の承認とAIの要確認は両立する。単純な一致率を品質指標にしない。

## Decision Log

2026-12-15 ユーザーがM3・M4の実装と動作確認を依頼。カタログは架空例の候補を保持し、評価対象はDB上で医師が採用した版だけとする。確認前に候補を閲覧できるようにし、署名の理由や原文を評価に転用しないための構成。固定セットとの混在を防ぐため、追加例のPDFを独立したディレクトリに置く。

2026-12-15 Codex 提案、未承認。既存の200件を固定して過去との比較を維持し、新規症例を別の回帰セット（以前の問題が再発しないか確認する症例群）にする。既存PostgreSQLに集計を保存する案を推奨する。ファイル配信より移行作業が増えるが、履歴・重複防止・管理者制御を既存構成で扱える。

2026-12-15 ユーザー承認。性能低下は警告、安全条件違反は不合格とする。理由コードは任意、評価データへの採用は専門家確認を必須とする。今回の実装はM1・M2まで。M3・M4は後続作業。

## Context and Orientation

作業起点は policylens 直下。backend/evals/run_quality.py の measure が症例を採点し、measure_run が生成利用量を加え、passes_gate が合否を決める。ops/check_release.sh は標準出力のJSONを保存する。frontend/app/operations/page.tsx は管理画面の入口。backend/app/workflows/case_decision.py の decide が署名時の解析と確定状態を決定する。以下の新規名は提案。実装開始時にこの計画と .agents/tasks/todo.md の進捗・検証結果を更新する。

## Plan of Work

### M1　固定評価と比較（2人日）

dataset/synthetic_policies/evaluation/labelled_cases.json の200件と参照PDF・適用ポリシーの内容から版を識別するハッシュを作る。backend/evals/run_quality.py の既存出力を保ち、実行ID、日時、評価形式版、データ版、検索方式、実際のモデル・代替モデル利用、設定版、試行数、指標の分子と分母を追加する。正解が承認の件数を分母、そのうち承認推奨の件数を分子とし、分母ゼロは未計測。誤保留は既存の false_pends、根拠不足などを含む承認は unsupported_approvals として別に数える。ポリシー版・サービスコード別に集計する。FAX別の正解がない評価からチャネル別精度を作らない。

backend/evals/compare_quality.py に compare_runs(baseline, candidate) を追加。重複・欠落IDや実行エラーは不合格。異なるデータ版、採点定義、検索方式、試行条件、記録不足は比較不能。比較元を明示し、モデル変更は差分表示する。既存の200件、エラー・根拠不足承認・不正推奨ゼロ、基準一致80%以上、充足引用実在100%、正解引用一致95%以上を維持。誤保留増加・承認再現率低下を警告し、比較可能な場合のみ処理時間の95パーセンタイルが20%超、同じ算定条件の推定費用が15%超増加したら警告する案。未計測や基準ゼロから増加率を作らない。絶対条件の合否と比較警告は独立表示。既存 --enforce の終了規則と --edge、both の制約を維持する。

backend/tests/evals/test_quality_report.py と新規 test_compare_quality.py で境界値、分母ゼロ、版違い、失敗、警告と合否の同時成立を確認する。誤保留14件は --trace-output の検証前後の判定と引用を突合し、検索不足、判定、検証後変更、不明に分類する。再実行はモデル差を記録し過去の直接原因と断定しない。

### M2　評価履歴と管理画面（2〜3人日）

backend/app/database/models/quality.py と同ディレクトリの __init__.py に QualityRun を追加。backend/alembic/versions/ の最新リビジョンを再確認し追加移行を作る。実行IDと検索方式を一意にし、日時、版情報、検証済み集計、合否、比較元ID、警告を保存する。backend/app/cli/import_quality.py でローカル評価JSONを検証し、許可した項目だけを一括登録する。失敗した評価も履歴に残し、比較元には選べない。症例ID、原文、例外本文、経路ログは取り込まない。

backend/app/routers/operations.py に GET /api/operations/quality を追加。既存の systemadmin 判定と deny 監査を再利用する。backend/app/services/ai_quality.py で最新20件と選択した実行・比較元の集計を返す。frontend/components/organisms/operations.tsx に Overview と AI Quality を設け、新規 ai-quality.tsx から選択時だけ React Query で取得。評価日時・版・件数、根拠不足承認、誤保留、承認再現率、推奨と引用の一致率、条件別内訳、履歴と警告理由を表示。未登録、取得失敗、比較不能、未計測を区別し、手動更新可能にする。既存の稼働監視と利用量表示は維持する。

backend/tests/test_operations.py と frontend/tests/operations.mjs で権限拒否、再取込、空状態、障害、切替を確認する。管理画面を開いただけでは推論も評価も走らない。

### M3　署名時の理由分類（1〜2人日）

frontend/components/organisms/case-actions.tsx の理由欄に任意の選択肢（根拠不足、ポリシー解釈、基準判定、追加資料、臨床判断、その他）を追加。backend/app/schemas/review.py の DecisionRequest に列挙型 feedback_code を追加し、backend/app/routers/review.py、decide、save_decision に渡す。backend/app/database/models/review.py の Decision に空値を許す理由コードと署名時の解析IDを追加移行で保存する。従来の理由入力・マスキング・監査を維持。既存行は不明のまま扱う。

M2のAPIに医師判断の集計を独立項目として追加。確定署名だけを症例と文書版ごとに1回数え、署名時AI推奨と医師判断の組合せ、理由分布、未分類件数を表示する。解析なし・履歴不明を区別し、最新解析への付け替えを禁止する。自由記述は返さない。backend/tests/services/cases/test_decision_audit.py とAPI試験で旧クライアント、無効コード、旧文書版、二重署名、解析欠落を確認する。

### M4　評価候補から再評価まで（2〜3人日）

確定署名で理由分類があるものを候補とする案。backend/app/database/models/quality.py に署名IDを一意とする候補を追加移行で定義。backend/app/routers/review.py で対象症例の閲覧と医師権限を毎回確認し、症例画面から候補を確認・見送り・合成例作成対象に分類する。状態変更と担当者を監査し、署名内容は変更しない。管理者には状態別件数のみ表示。署名後も対象医師が閲覧可能かを先に試験し、不可なら権限拡大せず運用を再協議する。

担当者が架空の資料、期待する基準判定、根拠ページと引用、推奨を作成する。原文・自由記述・実症例IDを複写しない。専門家確認と重複検査を経た項目だけを dataset/synthetic_policies/evaluation/feedback_cases.json に追加し、候補側に合成IDを記録する。backend/evals/run_quality.py に --feedback を追加して既存採点を再利用し、--edge や --enforce との併用を拒否する。評価失敗も別枠に表示。承認済み1例で新旧版を比較し、固定200件の分母が変わらないことを確認する。

## Concrete Steps

実装後、依存とローカルモデルが準備済みの隔離した合成デモ環境で実行する。既存の稼働環境には移行をかけない。リポジトリ直下から変更を反映したイメージを使用する。以下の /tmp/q1.json はコンテナ内の未使用名に毎回替える。

    docker compose run --rm migrate
    docker compose up -d api worker frontend
    docker compose exec -T api python -m pytest -q tests/evals tests/test_operations.py tests/services/cases/test_decision_audit.py
    docker compose exec -T api python -m evals.run_quality --search-mode fts --enforce --output /tmp/q1.json --trace-output /tmp/q1.jsonl
    docker compose exec -T api python -m app.cli.import_quality --input /tmp/q1.json
    docker compose exec -T api python -m evals.run_quality --search-mode fts --feedback --output /tmp/f1.json
    docker compose exec -T api python -m app.cli.import_quality --input /tmp/f1.json
    docker compose exec -T api python -m pytest -q
    python3 scripts/verify_fixtures.py
    (cd frontend && pnpm typecheck && pnpm build && node tests/operations.mjs && pnpm browser:smoke)

比較時は候補版を別ファイルで実行し取込コマンドに --baseline-id と初回の実行IDを渡す。評価が非ゼロ終了なら理由を確認し不合格を上書きしない。外部推論は使用しない。実行前にモデル設定とブラウザ試験の接続先がローカルであることを確認する。

## Validation and Acceptance

固定した試験用レポートで誤保留13→14、承認再現率23/36→22/36の警告を再現し、根拠不足承認を1件含む別の入力では不合格を確認する。実モデルの出力値を固定しない。http://localhost:3000/operations で管理者だけが集計を確認でき、二重署名の一人目で0件、確定後1件となること、候補の見送りで評価セットが変化しないこと、採用例の再評価を確認する。合格表示は合成評価の範囲に限定し本番公開判断と分離する。

## Idempotence and Recovery

同一ID・同一内容の取込は変更なし、内容相違は拒否する。候補作成も重複禁止。移行前に隔離DBをバックアップし、追加列は旧版から省略可能にする。障害時は取込を停止し旧UI・APIに戻す。履歴削除や破壊的な移行は行わない。

## Artifacts and Notes

backend/evals/README.md、docs/operations.md、docs/api-endpoints.md に指標の分母、比較条件、権限、再現手順を追記する。Review に試験件数と合成データのみの画面確認結果を記録する。期待する表示例は次の通り。

    Synthetic evaluation    200/200
    Approval recall         22/36
    False holds             14 (+1)   Review

## Interfaces and Dependencies

既存の FastAPI、SQLAlchemy、Alembic、Next.js、React Query を使う。GET /api/operations/quality?run_id=... は history、selected、comparison、feedback を返す。POST /api/cases/{case_id}/decisions は既存契約に任意の feedback_code を追加する。候補確認用の新規 POST /api/cases/{case_id}/feedback/{decision_id} は状態と任意の合成IDだけを受け付ける。新規外部サービスは不要。

## Outcomes & Retrospective

2026-12-15 M3・M4 完了。試験用の医師アカウントで確認操作を再現した。PostgreSQL 16の0013移行後、実APIとChromiumで確定署名、理由分類、選択、採用、管理者画面の1件集計を確認。合成APIのブラウザ試験で競合時の再確認、見送り、権限、モバイル幅を確認。バックエンド624件成功、ローカルモデル連携6件と任意のMedicare資料1件は隔離環境でスキップ。

一時SQLite環境で CASE-FB-001 をテスト採用し、Ollama qwen2.5:7b で同条件の2試行を比較。各回とも引用3/3、C1・C3は充足、C2は不明で要確認。想定承認に対し誤保留1件で差分0。モデルの精度改善や臨床的妥当性の確認は対象外。専門家の実承認と既存デモ環境への反映は行っていない。

2026-12-15 M1・M2 完了。backend/tests/test_quality_history.py で既存CSVの推奨を再生し、引用・基準は正解を使用。旧版ゲート不合格、新版合格、誤保留増加と承認再現率低下の警告を確認。PostgreSQL 16で0011→0012、CLIの登録件数1、1、再登録0を確認。実APIとChromiumで履歴切替、サービス別集計、390px幅を検証した。未認証401、看護師403、存在しない実行404をAPI試験で確認。

別途、過去に誤保留だった14件にローカルのqwen2.5:7b、all-minilm、SQLiteの簡易検索を各1回使用。全件の正解引用が一致し、10件が承認推奨、006-A、010-A、010-K、014-Aは要確認。4件ともC2でモデルの未充足判定が検証後も維持された。以前のOpenAI・PostgreSQL評価と条件が異なるため改善幅は算出しない。既存デモのDBや履歴は変更していない。

ホストでOCR関連3件が失敗したため、TesseractとPopplerを備えたローカルイメージで全体を再検証し608件成功、7件スキップ。リリース用の関連26件も成功。受付のブラウザ試験は検証用ポートを接続元に指定し、非同期のAI推奨に依存する区切り線の確認を医師画面に移して成功。M3・M4は未着手。

2026-12-15 初版。既存機能の調査と実装計画まで完了。見積もりは1名で7〜10人日、専門家のレビュー待ちとモデル実行待ちは別。実装・移行・動作試験は未実施。各段階で結果と残課題を更新する。

改訂記録 2026-12-15　既存の署名・評価・運用監視を再利用するため初版を作成。

改訂記録 2026-12-15　承認済みの判断、M1・M2の検証結果、再評価の制約を反映。

改訂記録 2026-12-15　M3・M4の採用条件と検証結果を追記。
