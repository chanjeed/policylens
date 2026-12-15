# PolicyLens API エンドポイントガイド

PolicyLens の FastAPI 実装を対象に、申請の受付から審査者の最終判断までを説明する。例はすべてローカルの合成データ用。実際の患者情報は使用しない。

- [最初に試す操作](#最初に試す操作)
- [エンドポイントと権限の一覧](#エンドポイントと権限の一覧)
- [受付と重複処理](#受付と重複処理)
- [案件の確認と資料の更新](#案件の確認と資料の更新)
- [RAGの判定とコパイロット](#ragの判定とコパイロット)
- [最終判断と監査](#最終判断と監査)
- [エラー対応](#エラー対応)

## 最初に試す操作

| 接続先 | 標準のCompose設定 | ローカル検証用のポート設定例 |
|---|---|---|
| 審査画面 | [localhost:3000](http://localhost:3000) | [127.0.0.1:33127](http://127.0.0.1:33127) |
| APIのベースURL | `http://localhost:8000` | `http://127.0.0.1:38127` |
| Swagger UI | [API仕様](http://localhost:8000/docs) | [検証用API仕様](http://127.0.0.1:38127/docs) |
| OpenAPI定義 | [openapi.json](http://localhost:8000/openapi.json) | [検証用openapi.json](http://127.0.0.1:38127/openapi.json) |

[起動手順](../README.md#run-locally)を参照。画面は同じホストの `/api/` を通してFastAPIを呼び出す。以下の手順ではAPIに直接接続する。

**RAGの結果を確認するなら、まず既存案件の閲覧から始める。** 新しいAI処理を起動せずに、根拠の引用と元ページの対応を確認できる。次の例はリポジトリ直下でPython 3と `httpx` を使って実行する。セッションCookieはメモリ内だけで保持する。

```python
import httpx

base = "http://127.0.0.1:38127"  # 標準設定では http://localhost:8000
with httpx.Client(base_url=base, timeout=15, trust_env=False) as api:
    print(api.get("/api/health").raise_for_status().json())
    api.post("/api/session", json={"account": "nurse"}).raise_for_status()
    cases = api.get("/api/cases").raise_for_status().json()["cases"]
    for case in cases:
        if case.get("service_code") != "SYN-SVC-001":
            continue
        path = "/api/cases/" + case["id"]
        review = api.get(path + "/criteria").raise_for_status().json()
        if not review["criteria"]:
            continue
        print(case["id"], review["policy"])
        for criterion in review["criteria"]:
            print(criterion["criterion_id"], criterion["status"])
            citation = criterion["citation"]
            if citation:
                print(citation["text"])
                print(f'{path}/documents/{citation["document_id"]}#page={citation["page"]}')
        answer = api.post(path + "/copilot", json={"question": "腰椎MRIの不足資料は？"})
        print(answer.raise_for_status().json()["answer"])
        break
    else:
        print("一覧に判定済みの腰椎MRI案件がありません。下の受付手順を確認してください。")
```

表示されるPDFのパスも認証が必要。ブラウザで開く場合は同じホストで審査ロールにログインし、案件詳細の **Policy & evidence → Evidence · p. 1** などから開く。Pythonのセッションはブラウザには共有されない。閲覧・質問は監査に記録される。

### 新規の合成案件を登録する場合

[デモ生成スクリプト](../scripts/prepare_demo.py) を `python scripts/prepare_demo.py --variant E` で実行すると、`.artifacts/demo/portal.json` と `fax.pdf` が生成される。次の例は受付を実際に登録するため、専用の検証環境でのみ使う。

```python
from pathlib import Path
import json
import httpx

base = "http://127.0.0.1:38127"
with httpx.Client(base_url=base, timeout=30, trust_env=False) as api:
    api.post("/api/session", json={"account": "provider"}).raise_for_status()
    payload = json.loads(Path(".artifacts/demo/portal.json").read_text())
    response = api.post("/api/intakes/json", json=payload).raise_for_status()
    case = response.json()
    print(response.status_code, case["id"], case["document_version"], case["due_at"])
```

`202 Accepted` は受付成功を表す。別ワーカーが資料を読み取り、該当する方針と臨床資料の根拠を検索し、基準ごとに判定する。処理後に上の閲覧例を再実行する。特定の案件を確認するには、受付で返った `id` を直接 `/api/cases/{case_id}/criteria` に指定する。合成Eの期待値は腰椎MRIの依頼と保存療法の2基準が `met`、保存療法の要約の添付が `unclear`。医師の最終判断はまだ記録されない。

## エンドポイントと権限の一覧

表は現行のデモ実装で許可される操作を示す。○は許可、×は権限なし、△は自分の医療提供者IDの案件だけ。案件の確定状態や資料版によっては、○・△でも更新できない。HTTPメソッドとパスの組み合わせで数える。

### 接続・認証

| メソッド | パス | 成功 | 説明 |
|---|---|---|---|
| GET | `/api/health` | 200 | 未認証でAPIとDBの接続、デモ認証の有効状態を確認 |
| GET | `/health` | 200 | 同じ処理を呼ぶ別名。OpenAPIには非掲載 |
| POST | `/api/session` | 200 | デモアカウントでログイン。Cookieを設定 |
| GET | `/api/session` | 200 | 現在のアカウント、ロール、権限を確認。認証必須 |
| DELETE | `/api/session` | 200 | ログアウト。有効なセッションの場合は同じデモアカウントの全セッションが失効 |
| GET | `/api/operations/quality` | 200 | System Admin 専用。合成評価の履歴・選択結果・比較を取得。任意の `run_id` で実行を指定 |

`GET /api/health` の例は `{"status":"ok","demo_accounts":true}`。ワーカーの稼働、OCRの成否、モデルの疎通はこの応答では分からない。

`POST /api/session` の入力は `{"account":"nurse"}`。デモ認証は `POLICYLENS_DEMO_ACCOUNTS=1` のときに有効。セッションは有効期間8時間の署名付きHttpOnly Cookieで、サーバー側でも失効を検査する。Cookieの値をログや共有資料に残さない。

`GET /api/operations/quality` は `history`（最新20件）、`selected`（選択した評価）、`comparison`（取込時に指定した比較元との差分）を返す。未登録なら空配列と2つの null を返す。評価はこのAPIから起動できない。登録は[評価手順](../backend/evals/README.md)を参照。

```json
{
  "account": "nurse",
  "role": "nurse",
  "capabilities": ["upload", "review_documents", "copilot", "retry_analysis", "approve_clear"]
}
```

| 表中のロール | ログイン時の `account` | 備考 |
|---|---|---|
| 提供者 | `provider`、`other-provider` | それぞれ `provider-demo`、`provider-other` に限定 |
| 受付 | `intake` | 受付情報を訂正できる |
| 看護師 | `nurse` | マスク済み資料と基準を確認し、条件を満たす場合のみ承認できる |
| 医師 | `physician`、`second-physician` | どちらも医師ロール。別アカウントで第二審査を行える |
| システム管理者 | `systemadmin` | 共通方針の管理専用。案件・受付APIは利用不可 |

### 共通方針の管理

`systemadmin` の `manage_policies` が必須。次のパスは `/api/policies` を起点とする。各版の `id` はUUIDで、業務上の方針IDとは別に発行される。

| メソッド | 相対パス | 成功 | 操作 |
|---|---|---|---|
| GET | 起点 | 200 | 全版の一覧 |
| POST | 起点 | 202 | multipartの `source`（cms、public、synthetic）と `file`（PDF）を登録 |
| GET | `/{id}` | 200 | 状態、設定、抽出ページ、履歴 |
| GET | `/{id}/pdf` | 200 | 原本を表示 |
| PUT | `/{id}` | 200 | 下書きの `definition` を保存 |
| POST | `/{id}/retry` | 202 | 失敗した抽出を再試行 |
| POST | `/{id}/search` | 200 | `query` で当該版のページを検索 |
| POST | `/{id}/publish` | 200 | 人の確認後に `confirmed: true` で公開・復帰 |
| POST | `/{id}/retire` | 200 | 公開版を検索対象から除外 |

保存・再試行・公開・退役では直近の `revision` をJSONで送る。競合は409、基準ページや入力の誤りは422。操作例は[Brunoテスト](../backend/tests/bruno/README.md)と[管理手順](rag.md#方針ライブラリの管理)に記載。

一覧・詳細では抽出中に `extraction_started_at`、`extraction_stage`（reading / analyzing / retrying）、`extraction_stage_started_at` を返す。時刻はUTC。成功例が3件以上なら直近最大10件の中央値を `estimated_duration_seconds` で返す。分類中の `extraction_batch` は1始まり、`extraction_batch_count` は送信予定数。各バッチの `extraction_timeout_seconds` は600秒を送信予定数で割り、小数点以下を切り捨てる。タイムアウト時は1回再試行する。

候補方式の下書きでは `definition.criteria[]` が原文・ページ・分類（`category`）を保持する。`definition.review_summary` は走査ページ数、候補数、未分類数、総バッチ数、上限で未送信のバッチ数を返す。分類失敗時も未分類のまま確認できる。保存時は分類と集計情報を含めずに採用した基準とメタデータを送る。候補状態での直接公開は422。

版の詳細は `index_status`（inactive / queued / building / retrying / ready）を返す。公開版の保存済み索引を使った検索は `mode` が `Hybrid · saved index` になる。索引作成だけでは管理者の `revision` は変わらない。

### 業務API

すべて認証必須。`{case_id}` は受付応答の `id`、`{document_id}` は資料の `id` で、どちらもUUID。本文は指定がない限りJSON。

| メソッド | パス | 成功 | 提供者 | 受付 | 看護師 | 医師 | 用途 |
|---|---|---|:---:|:---:|:---:|:---:|---|
| POST | `/api/document-requirements` | 200 | ○ | ○ | × | × | 申請前にプランとサービスに対応する書類の種類を照会する |
| POST | `/api/intakes/json` | 202 | △ | ○ | × | × | ポータル申請を受け付ける |
| POST | `/api/fhir/Claim/$submit` | 200 | △ | ○ | × | × | FHIR申請を受け付け、受付用ClaimResponseを返す |
| POST | `/api/intakes/fax` | 202 | △ | ○ | × | × | FAXのPDFを受け付ける |
| GET | `/api/cases` | 200 | △ | ○ | ○ | ○ | 審査キューを取得する |
| GET | `/api/cases/assignees` | 200 | × | ○ | ○ | ○ | 指定可能な審査担当者を取得する |
| POST | `/api/cases/{case_id}/assignment` | 200 | × | ○ | ○ | ○ | 担当者を変更・解除する |
| GET | `/api/cases/{case_id}` | 200 | △ | ○ | ○ | ○ | ロールに応じた案件詳細を取得する |
| POST | `/api/cases/{case_id}/analysis/retry` | 202 | × | ○ | ○ | ○ | 現行版の失敗ジョブを再実行する |
| POST | `/api/cases/{case_id}/information-requests` | 200 | × | ○ | ○ | ○ | 受付は下書き保存、看護師・医師は確認後の発行のみ |
| POST | `/api/cases/{case_id}/information-requests/{request_id}/responses` | 202 | △ | × | × | × | 発行済みの依頼に回答し再分析を登録する |
| PATCH | `/api/cases/{case_id}/intake-fields` | 200 | × | ○ | × | × | 受付内容を訂正する |
| GET | `/api/cases/{case_id}/identifiers` | 200 | × | × | × | ○ | 患者・医療提供者の識別子を表示する |
| POST | `/api/cases/{case_id}/documents` | 202 | △ | ○ | ○ | ○ | 資料を追送する |
| GET | `/api/cases/{case_id}/documents/{document_id}` | 200 | × | × | ○ | ○ | マスク済みPDFを表示する |
| GET | `/api/cases/{case_id}/documents/{document_id}/fax-fields/{field}` | 200 | × | △ | × | × | 確認対象の受付項目の値だけをPNGで表示 |
| GET | `/api/cases/{case_id}/documents/{document_id}/original` | 200 | × | × | × | ○ | 原本をダウンロードする |
| GET | `/api/cases/{case_id}/criteria` | 200 | × | × | ○ | ○ | 適用方針・基準判定・引用を確認する |
| GET | `/api/cases/{case_id}/policy/pdf?document_version=…&record_id=…` | 200 | × | × | ○ | ○ | 解析に使用した版の方針PDFを表示する。資料版の変更は409、適用版が不明または版IDの不一致は404 |
| GET | `/api/cases/{case_id}/tools/{tool}` | 200 | × | × | ○ | ○ | 参照ツールを呼び出す |
| POST | `/api/cases/{case_id}/copilot` | 200 | × | × | ○ | ○ | 案件や迅速期限について質問する |
| GET | `/api/cases/{case_id}/copilot` | 200 | × | × | ○ | ○ | 自分の質問意図の履歴を確認する |
| POST | `/api/cases/{case_id}/decisions` | 200 | × | × | 条件付き | ○ | 看護師は対象案件の承認のみ |
| GET | `/api/cases/{case_id}/feedback` | 200 | × | × | × | ○ | 確定署名に対応する候補と選択可能な合成例を取得する |
| POST | `/api/cases/{case_id}/feedback/{decision_id}` | 200 | × | × | × | ○ | 評価候補の選択、見送り、専門家確認後の採用を記録する |
| GET | `/api/cases/{case_id}/audit` | 200 | × | × | ○ | ○ | 案件の監査イベントを取得する |

## 受付と重複処理

### 任意の担当者設定

DBを `0011_case_assignment` に更新する。受付は看護師・医師を指定でき、看護師は自分または医師、医師は自分を指定できる。受付または現在の担当者が解除できる。担当の有無は閲覧・決裁権限に影響しない。

変更時は `{"assigned_to":"nurse","expected_assigned_to":null}` のように変更先と現在値を送る。未割当は `null`。競合や決裁済みの場合は409となるため、再取得して確認する。キューは `?assignment=mine` または `?assignment=unassigned` で絞り込める。

### 申請内容の照合と受付担当者による確認

Portal と FHIR は受信時、FAX は非同期解析完了時に照合する。同一提供者の加入者ID、サービスコード、診療日が一致する未決案件を対象とし、情報照会や判断の履歴がある案件は除外する。NPI、プラン、ポリシー、受診IDが双方にあり異なる場合は候補にしない。

- 候補が一件で、10桁のNPIと空でない診断コード集合が一致すれば自動統合する。構造化申請同士で双方にNPIがない場合は同一提供者アカウントを使う。同じPDFを含み診断コード集合も一致する場合も照合できる。数量（JSON の `requested_units`、FHIR の `item.quantity.value` は正整数）や見積額が異なる場合、候補が複数の場合は自動統合しない。
- 受付担当者は新しい案件の詳細の `duplicate_candidates` から旧案件を比較し、`POST /api/cases/{case_id}/duplicate` に `{"candidate_id":"旧案件のUUID","decision":"merge"}` または `"separate"` を指定する。権限外は403、再照合で対象外なら409。別件の判断と統合履歴は保存する。
- 統合後は最初の受付を残し、緊急化した場合はその時点から起算した72時間以内に期限を短縮する。提出履歴と重複しない資料を引き継ぎ、旧URLで統合先の詳細を取得できる。OCRが読めない場合や主要項目不足時は自動統合しない。

### 申請前の必要書類照会

Providerの **Request form** は `POST /api/document-requirements` に `{"plan_id":"DEMO-HEALTH","service_code":"SYN-SVC-001"}` を送る。両項目は必須で各64文字以内。会員IDや添付を含む余分な項目は422。受付権限が必要で、照会は監査される。照会はAIを呼ばず、案件の作成・期限の起算・正式な資料依頼を行わない。

公開済みの版だけを参照し、照会時点のUTC日付で有効な最新版を選んでからサービスコードを照合する。公開版が空の場合も評価用ファイルを参照しない。正式な審査は初回受付日時を基準にするため、再送や版の更新で案内と異なることがある。

| 応答の `status` | 表示と確認 |
|---|---|
| `matched` | 1件に特定。ポリシーID・版・タイトルと基準を横断して重複を除いた書類名を返す。 |
| `incomplete` | 1件に特定したが必要資料が未設定の基準がある。判明分だけを表示し、追加確認を促す。 |
| `unmatched` / `ambiguous` | 候補がない、または複数。書類なしとは判断せず一覧を未確定とする。 |

資料ごとのPDF選択は送信前にブラウザ内で照合する。未選択や一覧未確定、照会失敗の場合も **Submit anyway** で受付できる。選択内容は審査根拠に使わず、同じPDFを複数の資料に指定しても1ファイルとして提出する。受付後にワーカーが提出されたPDFを解析して根拠を確認する。

### FHIR申請

合成デモ用の [FHIR R4 Claim](https://hl7.org/fhir/R4/claim.html) と [Da Vinci PAS](https://hl7.org/fhir/us/davinci-pas/) に基づく部分実装。対象は申請と受付応答まで。実EHR認証、プロファイル全項目の適合検証、審査結果のFHIR返送は対象外。

画面で試す場合はProviderの **New Authorization Request** または受付の **New intake** から **Import FHIR Bundle (test)** を選ぶ。[合成申請例](../backend/tests/fhir-request.json)を選択し、**Submit request** → **View case** で `FHIR-MRI-1044`、迅速72時間、サービス `SYN-SVC-001` を確認する。通常のProvider申請は **Request form** を使う。

APIでの例はリポジトリ直下からローカルの合成デモへ送信する。

```python
from pathlib import Path
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000", trust_env=False) as api:
    api.post("/api/session", json={"account": "provider"}).raise_for_status()
    result = api.post("/api/fhir/Claim/$submit", headers={"Content-Type": "application/fhir+json"},
                      content=Path("backend/tests/fhir-request.json").read_bytes()).raise_for_status()
    assert result.json()["entry"][0]["resource"]["outcome"] == "queued"
    print(result.headers["Location"])
```

| 入力 | 受付規則 |
|---|---|
| Bundle | `collection`、最大100エントリ。参照は同梱の一意なfullUrlまたはResourceType/idで解決。Bundle.identifier の system と value が送信キー。 |
| Claim | activeかつpreauthorizationを1件。identifier.valueは提供者の受付番号。チャネル横断の照合には申請内容を使う。priorityはprocesspriorityのnormalまたはstat。期限はサーバーの初回受領から計算。 |
| Patient / Organization | 患者と申請元は各1個のidentifierを指定。申請元は例のprovider名前空間、米国NPIまたはデータセットの合成NPIを使用。Providerは本人のアカウントIDとの一致が必須。NPIの例は受付で試す。 |
| Coverage | 有効な主保険1件。beneficiaryとpayorはClaimの患者と保険者に一致。classのplanをプランIDとして使用。 |
| item / diagnosis | サービス1件、必要に応じてservicedDateを指定。診断はコードまたは同じ患者のConditionを参照。各コードはcodingを1個指定する。 |
| supportingInfo | valueAttachmentまたは同じ患者のDocumentReferenceを参照し、PDF本体をdataにbase64で格納。最大4件、各40 MiB。データセット内の相対パスを含め、URLだけの添付は422。サーバーはファイルやURLを取得しない。 |

成功時は応答Bundle先頭のClaimResponse.idとLocationが案件を示す。queuedは受付確認のみ。再送時も最新の審査状態はLocationの案件で確認する。権限不足は403、送信キーの内容変更・案件の不一致は409、非対応形式や参照不整合は422。エラーは既存APIのdetail形式。PortalへのFHIR誤送信も422。

検証は `backend/tests/bruno-fhir` で `bru run --env local --bail`、`frontend` で `node tests/fhir.mjs` を実行する。

### ポータル申請

`POST /api/intakes/json` の本文例。下記は添付なしのため受付の確認に使う。引用を検証する場合は冒頭の添付付きデモを使う。

```json
{
  "external_id": "DEMO-REQUEST-001",
  "submission_id": "DEMO-SUBMISSION-001",
  "member_id": "SYN-MEMBER-001",
  "provider_id": "provider-demo",
  "plan_id": "DEMO-HEALTH",
  "service_code": "SYN-SVC-001",
  "diagnosis_codes": ["M54.50"],
  "urgency": "expedited"
}
```

- `external_id` は任意の提供者側受付番号。提出履歴に保持し、番号だけでは統合しない。入力の `case_id` は `external_id` 省略時の別名。後続のURLには応答の内部UUIDを使う。
- `submission_id` は送信単位の重複判定キー。省略時は内容のハッシュを使う。同じ内容の再送では初回の受付時刻を維持する。内容を変えて同じ送信キーを使うと409。
- `urgency` は `standard`（既定、168時間）または `expedited`（72時間）。期限は初回受付から計算する。
- `diagnosis_codes` は最大30件。`documents` は最大4件の配列で、各要素に `filename` とPDFをBase64化した `content_base64` を指定する。デコード後の上限は1ファイル40MiB。
- `estimated_cost` は0〜10,000,000の整数。第二審査の判定に使う。その他の入力制約は[リクエスト定義](../backend/app/schemas/__init__.py)を参照。

### FAX申請

`POST /api/intakes/fax` は `multipart/form-data`。必須の `file` にPDFを1件指定する。任意項目は `external_id`、`provider_id`、`urgency`。同一提供者・同一PDFの再送は受付番号が変わっても元の案件を返す。優先度が異なる再送は409。

```python
# 冒頭と同様に、providerでログイン済みのhttpx.Clientをapiとする。
with open(".artifacts/demo/fax.pdf", "rb") as pdf:
    response = api.post(
        "/api/intakes/fax",
        files={"file": ("fax.pdf", pdf, "application/pdf")},
        data={"external_id": "POLICYLENS-DEMO-MRI", "urgency": "expedited"},
    )
    print(response.raise_for_status().json()["id"])
```

### 受付応答の例（抜粋）

```json
{
  "id": "00000000-0000-4000-8000-000000000001",
  "external_id": "DEMO-REQUEST-001",
  "status": "needs_review",
  "urgency": "expedited",
  "received_at": "2026-12-12T09:00:00Z",
  "due_at": "2026-12-15T09:00:00Z",
  "document_version": 1
}
```

## 案件の確認と資料の更新

`GET /api/cases` は `{"cases":[...]}` を返す。未確定案件を先に、期限、受付時刻、IDの順に並べ、最大100件を返す。現行APIにページ送りはない。既知の案件はIDで直接参照できる。

`GET /api/cases/{case_id}` で返る情報は次のとおり。

| 対象 | 主な項目 |
|---|---|
| 案件にアクセスできる全ロール | 受付概要、依頼履歴 `information_requests`。提供者には自分の案件の発行済み依頼だけを返し、`missing_fields` と `information_request_fields` は空にする |
| 受付・看護師・医師 | 内部確認用の `intake_review_fields`、ロール別の抽出項目 `fields`、資料一覧 `documents`。一覧には資料ID、表示名、版が入る |
| 看護師・医師 | `policy_id`、`policy_version`、`applied_policy`、`criteria`、`ai_recommendation`、`final_decision`、`second_review_pending`、主要履歴 `history`（最大20件） |

方針PDFの取得には案件詳細の `document_version` と `applied_policy.record_id` を使う。解析時の適用版を確認できない場合は `applied_policy` が null になる。各基準の `policy_page` と `supporting_policy_pages` は方針PDF内のページを示す。診療資料のページは `citation.page` で確認する。

- **確認と依頼**。添付不足で資料が1件もないときだけ `attachments` を依頼候補にする。提出済み資料の読取不良、未確認の受付項目、適用ポリシーは内部で確認する。確定・取下げ後は両方の候補を空にする。下書きの表示による通知送信はない。
- **訂正**。受付が `PATCH /api/cases/{case_id}/intake-fields` に例として `{"urgency":"expedited"}` を送る。ほかに `member_id`、`provider_npi`、`service_code`、`service_date`、`diagnosis_codes` を訂正できる。変更後の案件詳細が返る。迅速から通常へ戻すことはできない。
- **追送**。`POST /api/cases/{case_id}/documents` に `multipart/form-data` の `file` でPDFを1件送る。応答の `id` は資料ID。同一内容なら既存資料のIDとその資料の版を返す。
- **再分析**。受付内容の変更や新規資料の追加で案件の `document_version` が進み、再分析が登録される。旧版の結果は現行版の判定に使われない。判断を送る前に案件詳細から最新版を取得する。
- **受付用FAX項目の確認**。既定は無効。合成デモで `POLICYLENS_DEMO_ACCOUNTS=1` と `POLICYLENS_DEMO_FAX_PREVIEW=1` を設定すると、未確定案件の受付担当者にFAXの `documents[].fax_preview=true` を返す。`service_code`、`diagnosis_codes`（単一）、`urgency` が対象。現行版の抽出元をサーバーで照合し、OCRのラベル・値・位置・信頼度を確認できた場合だけ値の画像を返す。指定ページの閲覧は廃止。権限外・対象外項目は403、別案件や添付は404、処理中の版変更は409、安全に表示できない場合は422、変換停止は503。監査イベントは `intake_fax_field`。実データ環境では無効にする。
- **資料表示**。通常の資料取得はマスクした抽出テキストから再生成した `application/pdf`。レイアウトや表示範囲が原本と異なる。医師用の末尾 `/original` は原本を `application/octet-stream` で返す。`/identifiers` は `member_id` と `provider_id` を返す。

受付・看護師・医師の案件詳細では、適用ポリシーの要確認時に `policy_diagnostic` を返す。照合に使ったプラン・サービスコード・UTC受付日と原因（code、message）、対応（next_step）を表示する。公開済みの現行カタログで再照合しても保存済みの審査結果は変えない。

### AI分析の再実行

受付・看護師・医師には案件詳細で `analysis_status`（queued / running / failed / completed）と `can_retry_analysis` を返す。現行ジョブが failed、案件が needs_review で保存済み結果がない場合に **Retry AI analysis** を表示する。POST に現行版の `{"document_version": 1}` を送ると、同じジョブの試行回数をリセットし、202 と `{"analysis_status":"queued","document_version":1}` を返す。完了は案件詳細で確認する。資料版や期限、FAX閲覧範囲は変更しない。版違い・重複・対象外の状態は409。実行者と版を analysis / requeued に記録する。

## 追加情報依頼と回答

看護師・医師が `POST /api/cases/{case_id}/information-requests/compose` に `document_version`、`revision`（新規は0）、`suggestion_ids`（臨床候補を含む1〜24件）を渡すと、保存せずに英文 `message` と `source`（ai または template）を返す。IDは案件詳細の候補から取得する。内部確認項目は選択できない。生成前後に候補と版を照合し、変更時は409。2,000文字を超える場合は422。生成モデルが利用できない場合や根拠外の表現が含まれた場合は検証済みの定型文を返す。正式発行には別途臨床承認が必要。

候補の `source` は administrative（事務）、policy（公開要件）、analysis（AI解析で引用を確認できない要件）を表す。文面はテンプレートで、内部確認は含めない。デモでPlan IDがない場合、解析済みのデモプランと公開版が一致するときのみ、プラン確認の警告付きで臨床候補を表示する。

案件詳細の `information_request_suggestions` は事務候補（administrative）、臨床候補（clinical）、内部確認（internal）を区別する。内部確認は本文に含めない。受付には事務候補だけを返し、臨床下書きは `clinical_draft_pending` で存在だけを示す。

移行は `0007_clinical_drafts`。外部送信は行わず、割当Providerに対応するデモアカウントがある案件だけを扱う。`GET /api/cases?inbox=true` は通常の100件制限を適用せず、回答期限の早い順に、看護師・医師には現行版の未発行下書き、提供者には自分宛の未回答依頼を返す。

1. 受付が `POST /api/cases/{case_id}/information-requests` に `{"action":"save","document_version":1,"revision":0,"message":"Please attach the signed note.","due_at":"2030-01-02T10:00:00Z","requires_pdf":true}` を送る。版と日時は対象案件に合わせる。日時はタイムゾーン必須で、現在より後かつ決裁期限以内。メッセージは1～2,000文字。更新時は保存済みの `revision` を指定する。
2. 看護師または医師が新規（`revision=0`）または保存済みの内容を確認し、必要な修正を加えて同じURLへ `action=send`、`confirmed=true`（未確認は422）と最新の版・リビジョンを送る。発行後は `pended_info`。未回答の間は通常追送・訂正・決裁を拒否する。回答期限超過時も自動否認せず、遅れた回答を受け付ける。
3. 割当Providerが `POST /api/cases/{case_id}/information-requests/{request_id}/responses` に `multipart/form-data` で `message`（2,000文字以内）と `file`（新しいPDFを最大1件）を送る。PDF必須の場合は文章だけの回答を拒否する。任意の場合はどちらか一方でよい。
4. 回答受理時に案件ID・受付時刻・決裁期限を維持し、文書版を1増やして再分析を登録する。回答文は人が確認し、PDFは既存の根拠分析へ回す。受付には回答本文を返さない。看護師・医師は回答と最新版の資料・基準判定を確認する。

発行権限のない操作は403、他の提供者の案件は404。古い版、同じ依頼への再回答、同一PDFの再提出、連携先がない案件は409。期限や必須項目の不備は422。監査には操作、結果、IDと版を残し、本文は含めない。[Brunoの実行手順](../backend/tests/bruno-requests/README.md)を参照。

## RAGの判定とコパイロット

### どこで検索が走るか

```mermaid
sequenceDiagram
    participant U as 受付・審査画面
    participant A as FastAPI
    participant D as PostgreSQL
    participant W as ワーカー
    participant M as Ollama
    U->>A: POST /api/intakes/json または /fax
    A->>D: 申請・資料・分析ジョブを保存
    A-->>U: 202 案件IDと期限
    W->>D: ジョブと資料を取得
    W->>W: PDF抽出・必要時OCR・マスキング
    W->>M: 検索用の埋め込みを生成
    W->>D: 全文検索とベクトル検索で順位付け
    W->>M: 基準ごとの判定と根拠の選択
    W->>D: 引用を検証し、資料版ごとに結果を保存
    U->>A: GET /api/cases/{case_id}/criteria
    A->>D: 現行版の結果を参照
    A-->>U: 方針・判定・引用
```

図は資料と適用方針がある通常の処理例。管理者の検索テストは指定した方針の版に限定される。コパイロットへの質問は保存済みの解析結果を使う。

### 基準判定を読む

`GET /api/cases/{case_id}/criteria` の応答例（1基準のみ抜粋）。

```json
{
  "policy": {"id":"SYN-001","version":"1","plan_id":"DEMO-HEALTH","title":"Lumbar MRI"},
  "criteria": [{
    "criterion_id": "SYN-001-C1",
    "description": "The clinician's note expressly requests Lumbar MRI.",
    "status": "met",
    "required_documents": ["clinician request note"],
    "citation": {
      "document_id": "00000000-0000-4000-8000-000000000002",
      "page": 1,
      "text": "Requested service: Lumbar MRI."
    }
  }]
}
```

- `met` は充足、`not_met` は不充足、`unclear` は判断保留。矛盾があるときは `unclear` にも引用が付く場合がある。引用できない場合は `citation: null`。
- `policy` は適用した保険方針。`citation.document_id` は判定根拠となった提出資料のID。ページ番号は1始まり。
- `{"criteria":[],"policy":null}` は現行版の判定を取得できない状態。処理待ち、分析失敗、適用方針なし等が考えられる。案件詳細と `/audit` の `analysis` イベントを確認する。

### 質問・履歴・参照ツール

`POST /api/cases/{case_id}/copilot` に `{"question":"腰椎MRIの不足資料は？"}` のように1〜1,000文字の質問を送る。`answer` は回答文、`citations` は診療記録の引用、`mode` は通常時に `agent`、推論障害や無効な呼び出しで従来の質問分類を使う場合に `fallback` を返す。

Ollama の Function Calling で案件概要、提出履歴、資格確認（模擬）、コード、迅速案件の期限リスク、根拠検索から最大3件を選ぶ。引数はサーバーが固定し、モデルに案件IDや更新操作を指定させない。根拠検索では現行版のマスク済み解析ページと適用ポリシーの同一版を質問ごとに BM25 と埋め込みで順位付けする。各資料の上位2抜粋からモデルが選択した原文を返す。ポリシーのページは回答文に表示する。未解析・該当なしの場合は既存の判定または確認案内を返す。監査には質問・回答の全文を残さない。

| 質問例 | 参照先と動作 |
|---|---|
| What is this case about? ／ この案件の期限は？ | 現在の案件の概要と期限（UTC）。履歴は `case_info`。DB照会のみで引用は空配列 |
| 腰椎MRIの不足資料は？ | 現行版で未充足・不明の基準、必要資料、利用できる引用を返す |
| 迅速案件の期限リスクは？ | 審査キュー全体から期限超過または24時間以内に期限を迎える未確定の迅速案件を期限順に最大25件返す |
| なぜ？ | 同じ利用者・案件・資料版で直近の基準照会または期限照会を参照する |

`GET /api/cases/{case_id}/copilot` は自分の直近20件のイベントから質問意図を抽出し、`turns` に `intent`、`at`、`document_version` を返す。質問・回答の全文は含まない。

`GET /api/cases/{case_id}/tools/{tool}` は `{"tool":"policy","result":{...}}` の形式。次の5値から選択する。

| tool | 参照内容 |
|---|---|
| `case_info` | 案件ID、状態、緊急度、受付日時、期限、申請サービスとコード、診断コード、プラン、提出経路、PDF数、資料版、現行分析のポリシー。会員・提供者IDはマスク。サービス名は未記録なら公開カタログで一意に照合できる場合のみ補完 |
| `policy` | 適用方針のID・版・プラン・名称 |
| `history` | 案件状態と直近25件までの提出経路・受付時刻 |
| `code` | サービスコードと公開済み方針の照合結果 |
| `eligibility` | 加入資格のシミュレーション。実際の保険者への照会は行わない |

## 最終判断と監査

署名に任意の `feedback_code` を指定できる。値は `missing_evidence`、`policy_interpretation`、`criterion_assessment`、`additional_documentation`、`clinical_judgment`、`other`。既存の理由入力と署名条件は維持する。

閲覧・判断権限がある医師が `GET /api/cases/{case_id}/feedback` で候補を取得する。候補がなければ `candidate` は null。候補の `decision_id` 宛てに最新の `document_version` と `status` をPOSTする。`pending` から `selected` または `dismissed` へ、`selected` から `accepted` または `dismissed` へ進む。採用時だけ、確認した合成例の `case_id` と `digest` を `synthetic_id` と `fixture_digest` に指定する。版・状態の競合は409。再取得して内容を再確認する。採用と見送りは終端で、元の医師判断は変更しない。

管理者用 `GET /api/operations/quality` の `feedback` は確定件数 total、推奨と判断の組合せ matrix、理由別件数 reasons、候補状態別件数 candidates を返す。選択した評価履歴とは独立している。

**判断の送信は案件の状態を変更する。** 動作確認では合成の練習用案件を使う。AIの推奨と審査者の確定結果は別の項目で管理される。

`POST /api/cases/{case_id}/decisions` の入力例。版番号は必ず対象案件の最新値に置き換える。

```json
{
  "outcome": "partial",
  "reason": "Synthetic review completed for the documented service only.",
  "document_version": 2
}
```

- `outcome` は `approved`、`denied`、`partial`。AIが承認推奨で審査者も承認するときに限り理由を省略できる。理由を指定する場合は8〜3,000文字。
- 看護師は `approved` のみ送信できる。案件詳細の `nurse_approval_blocker` は承認可能なら `null`、それ以外は承認できない理由を示す。API は送信時にも [署名条件](adr/0009-nurse-approval.md) を検証する。
- 見積額と設定上のサービス費用の高い方が閾値以上なら、別の医師による同じ版・同じ判断での署名が必要。閾値は `POLICYLENS_HIGH_COST_THRESHOLD`、既定値は10,000。
- 応答は案件詳細。最初の署名が200でも、`second_review_pending: true` なら未確定。確定後は `final_decision` を確認する。
- `GET /api/cases/{case_id}/audit` は直近100件までの `events` を新しい順に返す。各項目の `event`、`at`、`account`、`role`、`outcome` を照合する。操作の拒否と医師による否認の判別には案件の `final_decision` も確認する。

## エラー対応

エラー本文の例は `{"detail":"stale_document_version"}`。入力検証の失敗は一律 `invalid_request` になるため、項目名・型・制約をSwagger UIと照合する。

| HTTP | 代表的なdetail | 確認内容 |
|---|---|---|
| 401 | `session_required`、`account_unavailable` | ログイン状態、アカウントの失効、デモ認証の有効化を確認 |
| 403 | `permission_required`、`intake_role_required`、`provider_scope_required` | ロールと提供者IDを確認 |
| 403 | `nurse_approval_blocked` | 案件を再取得し、看護師向けの `nurse_approval_blocker` と最新版の資料を確認 |
| 403 | `cross_origin_request` | 書き込み元のOriginと `POLICYLENS_ALLOWED_ORIGINS` を確認。Swagger UIで書き込みが拒否される場合は上のPython例を使う |
| 404 | `case_not_found`、`document_not_found` | IDの種類と所属案件を確認。他の提供者の案件も404になる |
| 409 | `submission_key_reused`、`case_already_decided` | 同一送信キーでの内容変更や、確定済み案件への更新を確認 |
| 409 | `masked_document_unavailable` | 現行版の分析結果と対象資料の抽出ページを確認 |
| 409 | `stale_document_version` | 最新の資料と判定を再確認してから判断する |
| 409 | `distinct_second_reviewer_required`、`second_review_outcome_conflict` | 別の医師による署名と先行判断との整合を確認 |
| 422 | `invalid_request`、`invalid_or_oversized_pdf`、`decision_reason_required` | 入力形式、PDFサイズ、判断理由を確認 |
| 503 | `database_unavailable` | DB接続とマイグレーションを確認 |

## 実装とテストの参照先

[ルート定義](../backend/app/main.py) ・ [認証と権限](../backend/app/services/auth.py) ・ [レスポンスの生成](../backend/app/presenters/__init__.py) ・ [申請受付](../backend/app/workflows/case_intake.py) ・ [最終判断](../backend/app/workflows/case_decision.py) ・ [参照ツール](../backend/app/agents/copilot/tools.py) ・ [APIテスト](../backend/tests/api/test_api.py) ・ [実モデルを使う画面テスト](../frontend/tests/live-review.mjs)
