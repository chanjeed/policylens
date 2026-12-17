# PolicyLens の Docker 構成

2026年12月16日にこの Mac で確認した構成。実線は通常の接続、点線は補助経路を表す。ポートの公開先はすべて 127.0.0.1。

```mermaid
flowchart TB
    browser["ブラウザ"]
    models[("ホスト上の MedCPT<br/>Query・Article・Cross")]
    cloud["外部 OpenAI API<br/>gpt-6-luna"]
    subgraph compose["Docker Compose · PolicyLens"]
        ui["frontend · Next.js<br/>3000"]
        api["api · FastAPI / Copilot<br/>8000"]
        worker["worker<br/>非同期審査・臨床記録の再順位付け"]
        db[("db · PostgreSQL 16 + pgvector<br/>5432")]
        local["ollama · qwen2.5:7b<br/>11434"]
        trace["phoenix · トレース画面<br/>6006"]
        init["migrate · Alembic<br/>正常終了"]
        ui -->|HTTP| api
        api -->|申請・ジョブ登録| db
        worker -->|ジョブ取得・結果保存| db
        init -.->|起動時にスキーマ更新| db
        api & worker -.->|フォールバック| local
        api & worker -.->|トレース送信先| trace
    end
    browser -->|画面| ui
    browser -.->|API ドキュメント| api
    browser -.->|監視| trace
    models -.->|読み取り専用| api & worker
    api & worker -->|文章生成| cloud
    classDef external fill:#fff2d9,stroke:#ae7617,color:#423112
    classDef store fill:#dcf6ed,stroke:#298568,color:#143b32
    classDef done fill:#eeeeee,stroke:#888,color:#444
    class cloud external
    class models,db store
    class init done
```

API と worker は DB を介してジョブを受け渡す。MedCPT は両コンテナ内で動作し、検索用のベクトルを生成する。worker は Cross Encoder で臨床記録の候補を6件から4件に絞る。

| ネットワーク | 用途 |
| --- | --- |
| ui | frontend と api の通信 |
| internal | DB、マイグレーション、API、worker、Ollama の内部通信 |
| openai_demo | API と worker から OpenAI への接続 |
| tracing / phoenix_ui | トレース転送と Phoenix 画面の公開 |
| model_setup | Ollama のモデル取得 |

DB と Ollama のモデルはボリュームに永続化する。Phoenix の作業領域は tmpfs。任意の fax-watcher はこの時点で未起動。

確認には `make status` と `make models` を使用する。図は設定上の経路を示し、実際の外部通信やトレースの到達は未検証。

[基本構成](../compose.yaml) · [MedCPT](../ops/medcpt.compose.yaml) · [Worker](../ops/openai-demo.compose.yaml) · [Copilot](../ops/openai-copilot.compose.yaml)
