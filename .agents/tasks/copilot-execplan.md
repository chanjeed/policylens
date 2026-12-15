# Single Agent で Copilot の処理状況を配信する

## Purpose / Big Picture
Case、Queue、Library、Policy、Operations で、質問から回答まで実際の処理段階が分かり、中断と再試行ができるようにする。

## Progress
- [x] 2026-12-15 Phase 0 現行テストと送信範囲を記録。実モデルの旧版比較は未実施。
- [x] 2026-12-15 Phase 1 SDK 模擬通信と OpenAI の5スコープを確認
- [x] 2026-12-15 Phase 2–3 共通 Agent と動的な読み取り操作の選択を実装
- [x] 2026-12-15 Phase 4–5 SSE と両画面の進捗、停止、再送信を実装
- [x] 2026-12-15 Phase 6 Docker 全件回帰、Playwright の中断・未認証・回答表示
- [x] 2026-12-15 Phase 7 OpenAI SDK 有効版へ切り替え、旧版の復旧確認、デモ実行
- [ ] 人間によるレビュー、同一条件での速度と費用比較

## Surprises & Discoveries
backend/app/agents/copilot/tools.py は既存モジュール。SDK 用には別名を使う。

Next.js が最初のイベントを完了まで保持する現象を再現。共通ミドルウェアで text/event-stream のみに no-transform を付加した。frontend/tests/copilot-proxy.mjs で再検証済み。

## Decision Log
2026-12-15 ユーザー指定により単一 Agent を使用。認可済み scope で is_enabled と指示を切替。ツール結果を追加推論へ渡さず、回答前の再認証と版確認を保つため本文は result のみとする。

## Outcomes & Retrospective
初期PoCはOpenAIで合成質問6件の選択成功。2026-12-15 にデモのAPIと画面を更新し、既存DBとモデル設定を引き継いだ。デモは agents_sdk と OpenAI、通常の Compose 既定は legacy。EDGE 50件はユーザー承認に従い照合集合から除外し、既存200件の固定ハッシュを維持した。復旧手順は docs/copilot-checks.md を参照。

## Context and Orientation
backend/app/routers/{copilot,workspace_copilot}.py が認証と監査を担う。agents/copilot/agent.py は Case の最大3ツール、queue.py は署名付き検索状態、workspace.py は他3画面を扱う。frontend/components/organisms/{case-actions,context-chat}.tsx が JSON を受信する。

## Plan of Work
0 現行の検索と履歴を固定する。1 SDK の疑似モデルでツール選択と再送停止を検証する。2–3 リクエスト単位の context から許可した操作だけを既存サービスに渡す。ページ送りは推論しない。4 POST の末尾に /stream を追加し、認証後に進捗、検証後に result と done、失敗時に error を送る。5 共通 fetch クライアントで分割受信と Stop を扱う。6–7 回帰試験後に合成データでデモする。

## Concrete Steps
backend で .venv/bin/python -m pytest -q -k copilot、次に全件を実行。frontend で pnpm typecheck と pnpm build を実行する。

## Validation and Acceptance
症例の不足条件、MRI履歴との複合質問、24時間以内のQueue、続く件数質問、承認判断の拒否を確認。権限外ツール、失効後の回答、履歴の外部送信はゼロ。切断時の解放と Next.js 経由の逐次受信を確認する。

## Idempotence and Recovery
DB変更なし。旧 JSON と legacy を維持し、SDK と配信を個別に無効化して再起動する。失敗した推論は自動再送しない。

## Artifacts and Notes
試験結果は同階層の todo.md の Review に記録。実モデルの時間・費用はモックと区別する。

## Interfaces and Dependencies
openai-agents の Runner.run_streamed と function_tool、FastAPI StreamingResponse、ブラウザの AbortController を使用。外部 tracing は無効。OpenAI は既存の合成デモ限定条件を維持する。
