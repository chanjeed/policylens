# 案件と評価履歴をページ単位で取得する

## Purpose / Big Picture

審査担当者と提供者は一覧で10、25、50件を選び、検索結果の続きや詳細から元の位置に戻れる。管理者は20件より古い評価結果を参照できる。

## Progress

- [x] 2026-12-17 既存の上限と権限、一覧の保存方法を調査した。
- [x] 2026-12-17 案件と履歴のAPIを変更した。
- [x] 2026-12-17 画面と復帰処理を変更し、APIとブラウザで検証した。

## Surprises & Discoveries

backend/app/routers/cases.py は通常一覧を100件に制限している。backend/app/services/deepeval_jobs.py は履歴の先頭20件だけを返す。

## Decision Log

2026-12-17 既存の呼び出し元を保護するため案件のページ指定を任意とする。検索文字列はURLのログへの記録を避けるため専用ヘッダーで渡す。DB変更は不要。

## Context and Orientation / Plan of Work

案件は認可済み範囲で絞り込み前の集計と絞り込み後の総件数を計算する。履歴は最新の実行状態を閲覧ページから独立させる。frontend/components/molecules/pagination.tsx を共用し、frontend/components/organisms/queue.tsx と case-detail.tsx ではアカウントごとに条件とページ、隣接する案件を保持する。

## Interfaces and Dependencies

FastAPIとSQLAlchemyを使い、page は1から、page_size は10、25、50とする。total は検索後の全件数。TanStack Query のキーにページと条件を含め、条件変更で先頭に戻す。

## Concrete Steps / Validation and Acceptance

ルートで make test-frontend、backend で .venv/bin/python -m pytest -q tests/test_queue_pagination.py tests/test_deepeval_jobs.py を実行する。frontend で pnpm start を起動し、別端末から node tests/queue-actions.mjs と node tests/operations.mjs を実行する。30件なら初期表示は10件、3ページ目からの復帰とフィルター時の先頭復帰、履歴の過去ページを確認する。

## Idempotence and Recovery

検証にはテストDBとモックを使う。有料評価を開始しない。反映時はAPI、画面の順に更新し、戻す際は画面から戻す。

## Outcomes & Retrospective / Artifacts and Notes

2026-12-17 追加の確認結果を記録。対象のpytestは14件成功。ホストにはTesseractがないため、OCRを含む全体は外部通信を切ったDockerで確認した。820件成功、6件スキップ。make test-frontend と queue-actions、review-assistance、operations、case-assignment の各ブラウザテストが成功した。案件の検索や表示用のサービス名・緊急度の並べ替えでは、マスク後の値の一致を優先し、サーバーで候補を順に読む。実環境での負荷は未計測。
