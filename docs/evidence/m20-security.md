# M20 セキュリティ検査（Debian構成）

**M20は検証した2構成でローカル合格。** Linux arm64の合成データ専用環境で確認した。GitHub Actionsとステージング昇格は保留。

## OpenVEX v3 適用後の再検査（2026-12-13）

[OpenVEX](../../ops/m20.openvex.json) に37種類のCVEを記録した。[照合処理](../../ops/check_vex.py) は Trivy の検査後に実行する。評価した compose.yaml の SHA-256、APIと画面のDockerイメージIDの組、サービス名、版・アーキテクチャを含む Debian パッケージURL、CVE が一致した `not_affected` だけを非該当とする。Trivyの元の報告は保持する。その他の HIGH・CRITICAL、照合不能、検査の異常終了は昇格を止める。ロックファイルはVEXの対象外。

| 検証版 | 元の検出行数 | 非該当 | 要確認 | 個人情報・アクセス制御 | 終了コード |
| --- | ---: | ---: | ---: | ---: | ---: |
| m20b2 | 90 | 90 | 0 | 12件合格 | 0 |
| library-20261213 | 90 | 90 | 0 | 14件合格 | 0 |

各構成でTrivyの検出はAPI 81行、画面9行（合計HIGH 88行、CRITICAL 2行）。v2では26種類79行が非該当で、残る11行により終了コード1となった。v3では承認を受け、下記のlibxml2 6種類とExpat 5種類を検証済みの構成に限り `not_affected` とした。合計37種類90行の判定は業務入力からの影響評価に基づく。パッケージの脆弱性自体は残っている。

両版の OS 層、CVE・パッケージURL・重大度の組、非root実行設定、OCRと文書入力の処理を比較した。検証版 `library-20261213` で追加された管理者の方針PDFは `backend/app/policy_api.py` の受付後に `policy_extraction.py` の `read_pdf` を使う。初期投入は `policy_seed.py` から同じ関数を使う。追加マウントは初期投入用の読取専用PDFディレクトリであり、辞書・フォント設定の変更はない。`m20b2` のVEXだけでは検証版 `library-20261213` の90行すべてが保留になることを確かめ、検証版 `library-20261213` のIDを別に登録した。

両構成でVEXの照合テスト8件、Bandit、Gitleaks、ロックファイル検査が合格した。検査後の失敗を指定した `FAILED_GATE=security` はBLOCK（終了コード1）、通常の `FAILED_GATE=none` はPASS（終了コード0）を確認した。各構成の専用DB・ネットワークを再利用し、デモDBは使用していない。

### XML関連11種類の調査

[Debian Security Tracker](https://security-tracker.debian.org/tracker/data/json) で Debian 13 の全11件が open。libxml2 は `2.12.7+dfsg+really2.9.14-2.1+deb13u3`、Expat は `2.9.0-1~deb13u1`。表中の「次回予定」は取得時に `next_point_update` が設定されていたもの。提供時期・修正済みの版は未確定。Debianの緊急度とTrivyの重大度は異なる。

| CVE | 業務入力との関係 | 配布元 |
| --- | --- | --- |
| [CVE-2026-6653](https://security-tracker.debian.org/tracker/CVE-2026-6653) | CRITICAL。固定辞書はXARではなく、申請由来のDTDを解析する経路を確認できない。 | open |
| CVE-2026-86138 | 利用者が辞書アーカイブのXML名を指定する機能はない。 | 次回予定 |
| CVE-2026-86140 | 申請資料からDTD検証時の要素整形へ渡す機能はない。 | 次回予定 |
| CVE-2026-86142 | XPointer式を入力・評価する機能は見当たらない。 | 次回予定 |
| CVE-2026-86143 | Tesseractは辞書を読む。XARの書出しによるXML出力は使わない。 | 次回予定 |
| CVE-2026-86144 | XIncludeの処理要求や申請資料からのXML取込みは見当たらない。 | 次回予定 |
| CVE-2026-113351 | Fontconfigは解析単位にパーサーを生成・解放する。リセット再利用は見当たらない。 | open |
| CVE-2026-115506 | Fontconfig設定の実体展開に申請内容を渡す経路は見当たらない。 | open |
| CVE-2026-117610 | 使用する初期化処理に外部実体ハンドラの登録は見当たらない。 | open |
| CVE-2026-118370 | 属性を供給するのはFontconfig設定。PDFから設定への変換はない。 | open |
| CVE-2026-137992 | Fontconfig設定のDTD宣言を申請者が変更する機能はない。 | open |

**辞書の読込み。** [Tesseract 5.5.0-1](https://deb.debian.org/debian/pool/main/t/tesseract/tesseract_5.5.0-1.dsc) の `src/ccmain/tessedit.cpp:81–91` と `src/ccutil/tessdatamanager.cpp:59–104` を照合。libarchiveに渡すファイルは言語辞書である。[libarchive 3.7.4-4+deb13u1](https://deb.debian.org/debian/pool/main/liba/libarchive/libarchive_3.7.4-4+deb13u1.dsc) の `libarchive/archive_read_support_format_xar.c:483–517,3171` はXAR形式の判別とXMLの読込みを行う。両イメージの英語辞書の先頭はXAR識別子ではない。辞書と親ディレクトリはroot所有でグループ・他ユーザーに書込権限なし。辞書SHA-256は `7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2`。OCR入力は固定引数で描画したPNG。

**フォント設定。** [Fontconfig 2.15.0-2.3](https://deb.debian.org/debian/pool/main/f/fontconfig/fontconfig_2.15.0-2.3.dsc) の `src/fcinit.c:57,89` と `src/fcxml.c:3502–3579,3610–3682` では設定ファイル等をExpatに渡す。両イメージの `fc-conflist` で有効な35ファイルはすべてroot所有、グループ・他ユーザーに書込権限なし。辞書と設定の環境変数による上書きは確認されなかった。

**調査の限界。** 各版でネットワークなし・読取専用のコンテナに合成FAX3件を生成し、6ページをOCRで処理。18項目すべて一致し、別途テキストPDF17ページを読み込めた。動的リンカーの参照情報は関数の実行や引数の証明にはならない。通常入力での確認と対象版のソースの照合による評価であり、すべてのPDF・実行環境に対する安全性は未証明。実行時の上書きはファイルのハッシュだけでは検知できない。辞書・設定の持込み、外部アーカイブ受付、環境変数・マウント・実行権限変更時は再評価する。

## VEX導入前の条件と変更点

- HIGH または CRITICAL が1件でも残れば失敗。修正版の有無で除外しない。使用した Trivy は 0.77.0、DB 更新時刻は 2026-12-12 13:08 UTC。比較の両側で同一DBを使用した。
- Next.js 16.3.2 から 16.4.6、sharp 0.35.4 から 0.35.6 に更新。Node.js はビルド側と同じ Debian 12 を使い、実行時に不要な npm や Corepack を同梱しない。API は Python 3.12 の Debian 13 系に固定。両イメージに Debian の更新を適用した。
- 画面のイメージとロックファイルの検査結果を別ファイルに保存する。Trivy が途中で失敗しても後続の検査を実行し、最終的にゲートを失敗させる。従来は最初のイメージ検査で止まり、両イメージが合格した場合にはロックファイルの結果が画面イメージの結果を上書きする設定だった。
- 個人情報テストの一部は PostgreSQL で pgvector を使う。従来の単独実行では DB を起動せずに1件失敗したため、Compose の依存順に DB の起動とマイグレーションを行うよう修正した。

## VEX導入前の検証結果（2026-12-13）

`FAILED_GATE=none` で終了コード1。意図的な失敗を指定しない実検査で Trivy が昇格を止めた。Bandit（`-ll -ii`）の指摘・解析エラーなし、Gitleaks の履歴30コミットに検出なし、個人情報とアクセス制御は12件合格。

| 対象 | 更新前の件数 | 更新後 HIGH | 更新後 CRITICAL | 更新後合計 | 重複を除いた指摘ID数（更新後） |
| --- | ---: | ---: | ---: | ---: | ---: |
| API イメージ | 95 | 80 | 1 | 81 | 35 |
| 画面イメージ | 68 | 8 | 1 | 9 | 6 |
| 画面ロックファイル | 8 | 0 | 0 | 0 | 0 |

件数は Trivy が返した検出行の数。同じIDが複数パッケージやファイルに現れるため、行間の合算はしない。画面イメージでは Node.js パッケージ由来の43件が0件となった。API では Poppler の依存を満たすために `gpg` を明示し、GnuPG 一式の導入を避けた。両イメージで残る検出行はすべて Debian パッケージ由来で、今回の DB では修正版の記載がない。

| 対象 | CRITICAL | パッケージ | Trivy の状態 | 次の確認 |
| --- | --- | --- | --- | --- |
| API | CVE-2026-6653 | libxml2 | affected | Tesseract から libarchive 経由の依存を確認済み。Debian 13 の修正状況を追跡し、新版で OCR を再評価する。 |
| 画面 | CVE-2023-45853 | zlib1g | will_not_fix | Debian 12 の判断根拠と実行環境に含まれる機能を確認し、保守対象の代替構成を評価する。 |

当初は影響評価が完了するまで昇格を停止した。v3でも検査の重大度の閾値は維持している。

検査した `m20b2` のイメージIDは以下のとおり。

- API `sha256:597ac7c4c6c6d9ca94146fbc01c4e1dbf221f1a807368317ab7180be9da9f0bc`
- 画面 `sha256:1747c095869fb960ad2ec5deec63d213af813c778cbc83dceb47cd82a3850934`

## 回帰確認

最終イメージでバックエンド28件（個人情報・権限12件を含む）、OCR 18項目、Chromium の受付・追加提出・権限、実分析の引用とPDF、Copilot 2問が合格。FastAPI のテストで Starlette の httpx に関する非推奨警告が1件出た。7B モデルの合成4症例 A・E・H・D は基準12/12・正解引用11/11が一致。M17の200症例全件評価は今回は再実行していない。

判定スクリプトの単体検証では、正常時と個別の失敗5通りを模擬して終了コードを確認した。合成コントロール単独では `FAILED_GATE=security` が BLOCK、`none` が PASS。これらは実際のセキュリティゲートの合格や GitHub 上の昇格証跡には含めない。

## VEXを含む判定の再現

検証用の新規プロジェクトを選び、[README](../../README.md) の初期設定に従って DB パスワードを環境変数に設定する。ビルド前に公式ベースイメージ、検査前に pgvector、Bandit、Trivy と DB、Gitleaks を用意する。実行はリポジトリのルートから行う。

```sh
export COMPOSE_PROJECT_NAME=policylens-security-check
export POLICYLENS_IMAGE_TAG=m20b2
python3 -m unittest discover -s ops -p test_vex.py
FAILED_GATE=none bash ops/check_release.sh security
```

上記は `674cbbb` の `compose.yaml` と検証済み `m20b2` イメージがある場合の手順。`library-20261213` は別途検証した作業ツリーの構成に限る。対応するSHA-256は [PROFILES](../../ops/check_vex.py) を参照。別ビルドには別タグで `docker compose build api frontend` を実行する。新IDは再評価するまで非該当扱いにならない。上書きファイルや別のマウントを使う構成は対象外。

通常実行では `.artifacts/evidence/security/` の `*-advisories.json` が原本、`api-vex.json` と `frontend-vex.json` が判定、`exit-code.txt` が終了値。今回の隔離検査では `.artifacts/m20-vex/v3-reviewed.HdISGH/` と `.artifacts/m20-vex/v3-library.PuPtfn/` の配下に保存した。失敗を指定した実行の結果は次の実行前に `.artifacts/evidence/negative/` に退避した。昇格判定には実際のイメージと評価した実行構成を使う。
