# PolicyLens バックエンドの読み方

画面共有では [質問別のコードとテスト](client-qa.md) から該当する質問を開く。例として「AIが承認するのか」を説明するなら、次の3か所を順に示す。

1. [`finalize_review()`](../../backend/app/services/analysis/review.py#L124) が条件を満たす案件に承認を推奨する。
2. [`finish_job()`](../../backend/app/workers/case_analysis.py#L71) が推奨と書類の版を保存する。この時点での状態は `ready` または `needs_review`。
3. [`decide()`](../../backend/app/workflows/case_decision.py#L14) が審査者の署名を受け、必要な署名が揃ったときに判定を確定する。

## 画面共有で開く5つの業務フロー

| 業務 | 入口 | ここで追える分岐 |
|---|---|---|
| 申請受付 | [`_record_intake()`](../../backend/app/workflows/case_intake.py#L57) | 再送、既存案件への関連付け、新規作成 |
| AI審査 | [`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) | 方針なし、根拠不足、評価と検証 |
| 最終判断 | [`decide()`](../../backend/app/workflows/case_decision.py#L14) | 署名条件、二次審査待ち、確定と監査 |
| 保険方針の抽出 | [`process_policy_once()`](../../backend/app/workflows/policy_extraction.py#L12) | 処理対象の取得、抽出、失敗時の下書き保存 |
| 案件Copilot | [`run()`](../../backend/app/workflows/copilot.py#L11) | 質問の保護、ツール選択、根拠付き回答 |

## 業務別ガイド

| 知りたいこと | 読みどころ |
|---|---|
| [全体の構成](architecture.md) | API、ワーカー、データベースの分担 |
| [申請から署名まで](case-lifecycle.md) | 再送、重複、期限、二次審査 |
| [AI審査](ai-analysis.md) | 検索、引用照合、条件別の検証、推奨 |
| [保険方針の取り込み](policy-extraction.md) | PDFからの抽出、確認、公開、適用版 |
| [Copilot](copilot.md) | 質問と会話の保護、ツール選択と根拠 |
| [個人情報と権限](privacy-and-security.md) | 表示制御、モデル入力、監査記録 |

## 合成データで動作を示す

リポジトリ直下で、既存のAPIコンテナが起動している場合に実行する。数量の根拠が足りないときの判定と、高額案件で二人目の署名が必要になることを確認できる。

```sh
docker compose exec -T api python -m pytest -q \
  tests/evals/test_decision_trace.py::test_pipeline_reports_count_override_without_exposing_the_cited_passage \
  tests/services/cases/test_core.py::test_high_cost_case_needs_distinct_physicians_on_current_version
```

期待する結果は `2 passed`。これらのテストでは合成データと固定した応答を使う。実際のAIモデルの臨床精度は別途評価する。

## ガイドを更新する開発者へ

関数へのリンクには表示名を `関数名()`、リンク先を `ファイル.py#L定義行` として記載する。テストへのリンクは質問集の日本語ラベルを残し、リンクタイトルにテスト関数名を指定する。行番号が変わった場合は、`backend/` で `python -m pytest -q tests/test_backend_guide.py` を実行すると修正先が分かる。

業務の順序と分岐は `app.workflows` に置く。AI審査の入口は `app.workflows.case_analysis.analyze_case`。個別の処理や型は `intake`、`passages`、`assessment`、`review` など定義元の公開名から直接読み込む。`pipeline` の旧名は既存の呼び出し元との互換用に残している。負荷計測では書類読取と項目抽出の時間を測るため、`scripts/check_pipeline_load.py` が `_read_documents` と `_extract_fields` を差し替える。
