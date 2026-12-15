# AIが示した根拠をどう確認するか

[`analyze_case()`](../../backend/app/workflows/case_analysis.py#L13) が全体の入口。審査基準ごとに関係する記述を探し、候補をモデルに渡して評価する。この検索を組み合わせる方式をRAGと呼ぶ。

## 1. どの書類と方針を使うか

[`prepare_review()`](../../backend/app/services/analysis/pipeline.py#L60) が書類の項目を抽出し、[`scrub_pages()`](../../backend/app/services/analysis/intake.py#L133) で識別情報をマスクする。[適用する方針](policy-extraction.md)を一意に選べない場合は `applicable_policy` を不足項目に加え、評価を止める。[`build_passages()`](../../backend/app/services/analysis/passages.py#L35) はページ番号と書類IDを維持して文章を分割する。

## 2. 何をモデルに渡すか

[`retrieve()`](../../backend/app/services/analysis/retrieval.py#L30) は先に患者書類を検索する。[`fuse()`](../../backend/app/services/policies/search.py#L293) は語句とベクトルの順位を合成する。通常は上位4件、MedCPTによる再ランキングが有効なときは6件から4件を選ぶ。患者側の根拠が全基準で空なら方針検索とAI評価を省く。

方針PDFのどこまでを検索し、どの文章を審査モデルに渡すかは、次の3段階で確認できる。

1. **検索範囲**　[`load_rules()`](../../backend/app/services/analysis/passages.py#L68) は同梱の合成方針ではPDF全体を文章に分割する。ライブラリの登録済み方針では、該当版の全審査基準が参照する引用ページと補足ページに絞る。
2. **検索結果**　[`retrieve()`](../../backend/app/services/analysis/retrieval.py#L30) が基準ごとに候補を順位付けする。登録済み方針では保存済みインデックスを優先し、利用できない場合にその場で検索する。インデックスの検索結果が空でも再検索はしない。
3. **審査モデルへの入力**　[`_model_input()`](../../backend/app/services/analysis/assessment.py#L114) は各基準の引用・補足ページにある候補から上位2件までを方針の抜粋として渡す。代替条件がある場合は各条件の文を使う。[`assess_criteria()`](../../backend/app/services/analysis/assessment.py#L151) は代替条件を同じバッチにまとめ、モデルが選んだ患者書類の参照番号を原文に戻す。 同一申請の継続ページにある臨床所見と添付の有無を別々に判定する。書類名から検査種別や部位を補わない。

## 3. なぜAIの「充足」がそのまま採用されないのか

例として「通院回数が条件に届かないが、モデルが充足と回答した」場合を追う。

1. [`validate_path()`](../../backend/app/services/analysis/evidence.py#L21) は候補に存在する引用かを照合する。回答の重複・欠落、無効な引用は `unclear` になり、理由は区別して記録できる。
2. [`evaluate_support()`](../../backend/app/services/analysis/clinical_rules.py#L16) は否定や矛盾を確認する。[`count_supported()`](../../backend/app/services/analysis/numeric_rules.py#L14) が数量の裏付けを確認できないと、判定は `unclear`、理由は `unsupported_count` になる。
3. [`validate_criteria()`](../../backend/app/services/analysis/review.py#L29) は代替条件ごとの結果を集約する。一つでも充足すれば `met`、全て不充足なら `not_met`、残りは `unclear`。指定された場合に判定履歴へモデル回答、検証後の値、理由を追加する。
4. [`finalize_review()`](../../backend/app/services/analysis/review.py#L123) は基準が存在し、全て充足し、不足項目・確認フラグがなく、追加の臨床的裏付けも不要な場合に限り承認を推奨する。合成以外の方針には人による確認フラグが付く。

[審査者の署名](case-lifecycle.md) ・ [質問別のコードとテスト](client-qa.md)
