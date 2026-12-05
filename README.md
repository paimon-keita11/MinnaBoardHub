# みんなの掲示板 (MinnaBoardHub)

Docker環境で構築された掲示板サイトです。Vue.js（フロントエンド）、Flask（バックエンド）、PostgreSQL（データベース）を使用しています。

## 技術スタック

- **Frontend**: Vue.js 3
- **Backend**: Flask (Python 3.11)
- **Database**: PostgreSQL 15
- **Container**: Docker & Docker Compose

## 必要な環境

- Docker (20.10以上)
- Docker Compose (2.0以上)

## セットアップ手順

### 1. リポジトリのクローン

```bash
git clone <repository-url>
cd MinnaBoardHub
```

### 2. 環境変数の設定

```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

生成コマンドを2回実行し、別々の値を `.env` の `DB_PASSWORD` と `BOARD_SECRET_KEY` に設定します。Windows PowerShell では `Copy-Item .env.example .env` も使えます。

以前の構成で作成済みの PostgreSQL ボリュームがある場合、`.env` を変更したあと、既存 DB に接続して `\password postgres` で同じパスワードを設定してください。別の DB ユーザーを使用している場合は、そのユーザー名に置き換えます。テーブルの移行はバックエンド起動時に実行され、既存の投稿は旧投稿として表示されます。

### 3. Docker Composeで起動

```bash
docker compose up --build
```

初回起動時は、イメージのビルドと依存関係のインストールに時間がかかります。

### 4. アプリケーションへのアクセス

- **フロントエンド**: http://localhost:8080
- **バックエンドAPI**: http://localhost:5000
- **データベース**: Compose 内部ネットワークの `db:5432`

## 使用方法

閲覧はログインせずに利用できます。投稿や支援の前に、画面上部からアカウントを作成するかログインしてください。投稿者名にはログイン中のユーザー名が使われます。

### スレッドの作成

1. ホームページで「新規スレッド作成」ボタンをクリック
2. タイトルと内容を入力
3. 「スレッドを作成」ボタンをクリック

### 返信の投稿

1. スレッド一覧からスレッドをクリックして詳細ページを開く
2. ページ下部のフォームに返信内容を入力
3. 「返信を投稿」ボタンをクリック

### 支援

`.env` に PAY.JP v2 の `PAYJP_PUBLIC_KEY` と `PAYJP_SECRET_KEY` を両方設定すると、支援ページで100〜10,000円のカード決済が使えます。まずテスト鍵と [PAY.JP のテストカード](https://docs.pay.jp/v2/guide/developers/testcards) を使ってください。

カード入力と本人認証は [PAY.JP Payments.js](https://docs.pay.jp/v2/guide/payments/paymentwidgets) が処理します。認証後の戻り画面と支援履歴の「結果を確認」は、サーバーが PAY.JP に問い合わせて結果を表示します。履歴の「再開」では同じ Payment Flow を使います。本番鍵を利用する際は HTTPS が必要です。

## APIの保護とログ監視

- セッションを使うクライアントは `GET /api/auth/session` で Cookie と `csrf_token` を取得し、書き込みリクエストに `X-CSRF-Token` ヘッダーを付与します。登録・ログイン・ログアウトのレスポンスには更新済みのトークンが含まれます。
- APIのリクエスト本文は64 KiB、スレッドのタイトルは200文字、投稿本文は5,000文字までです。アクセス元ごとに通常のAPIは毎分120件、登録とログインは合計で10分に10件までです。投稿は1アカウントにつき10分に10件までです。制限時は `429` と `Retry-After` を返します。
- `docker compose logs -f backend` でバックエンドのログを確認できます。監視基盤には `security` に続く JSON を取り込み、`rate_limit_exceeded`、`login_failed`、`csrf_rejected`、`origin_rejected`、`request_too_large`、`database_error` などの `event` を集計します。レート制限の警告は、各時間枠で初めて上限を超えたときに記録します。
- 本番では `BOARD_LOCAL_HTTP` を設定せず、HTTPSの同一オリジンに `frontend/dist` と `/api` を配信します。`/support` を含むSPAのルートは `index.html` にフォールバックさせ、`/support` のアクセスログにはクエリを記録しない設定にします。別オリジン構成では `CORS_ORIGIN` に許可するHTTPSオリジンを完全一致で指定します。
- 信頼できるリバースプロキシ経由だけでバックエンドに到達する構成では、そのプロキシが転送ヘッダーを管理するよう設定し、`TRUSTED_PROXY_HOPS` に信頼する段数を指定します。バックエンドに直接接続できる環境では、既定値の `0` を使用します。

## GitHub Actions

PRの作成・更新と `main` へのプッシュで [CIワークフロー](.github/workflows/ci.yml) が実行されます。GitHubの Actions タブから手動実行もできます。APIテストは一時的な PostgreSQL 15 で旧スキーマからの移行まで検証します。フロントエンドでは `npm ci`、lint、本番用ビルドを実行します。PAY.JP通信はモックするため、GitHub Secretsの登録は不要です。

PRの Checks タブにある **Issue regression checks (PostgreSQL)** で、各Issueの対策を確認できます。

| Issue | CIで検証する項目 |
| --- | --- |
| #1〜#6 | Flask-CORS が依存に入っていないこと、CORS が許可リストに完全一致すること |
| #7〜#8 | 本番向け設定でデバッグ無効、DBパスワード必須、DBを内部ネットワークに限定 |
| #9〜#13 | 投稿者の認証とセッション失効、入力と本文サイズの上限、レート制限、CSRF拒否 |
| #14 | ログイン失敗やレート制限の構造化ログ、認証情報の非出力、ログローテーション |
| #15 | 決済の再試行で同じキーを使うこと、本人だけが決済結果を確認できること、PAY.JPの結果で完了判定すること |

各バックエンドテストでは、対象ファイルの欠落、実行されたテストが0件、テストのスキップを失敗扱いにします。フロントエンドではロックファイルを確認してから依存関係をインストールします。

#14 の異常検出は同じアクセス元から10分間の固定枠内でログインに5回失敗したときに動作し、枠内で一度だけログに警告を記録します。テストでは4回目までは警告なし、5回目で警告1件、6回目で重複なしを確認します。

#15 の完了判定は、サーバーがPAY.JPから取得した決済ID・通貨・金額が保存済みの支援記録と一致し、決済状態が成功になった時点です。CIでは失敗後の再試行、決済結果を参照できるユーザーの範囲、設定がない場合に決済APIを呼ばないことも検証します。

ログの外部通知とPAY.JPへの実接続は、運用環境で検証してください。

## APIエンドポイント

### スレッド関連

- `GET /api/threads` - スレッド一覧を取得
- `POST /api/threads` - 新しいスレッドを作成
- `GET /api/threads/<id>` - 特定のスレッドとその返信を取得

### 返信関連

- `POST /api/threads/<id>/posts` - スレッドに返信を投稿

### ヘルスチェック

- `GET /api/health` - APIの状態確認

## 開発

### バックエンドの開発

```bash
cd backend
# 仮想環境を作成（推奨）
python -m venv venv
source venv/bin/activate  # Windows: venv\Scripts\activate

# 依存関係をインストール
pip install -r requirements.txt

# アプリケーションを実行
python app.py
```

### フロントエンドの開発

```bash
cd frontend
# 依存関係をインストール
npm install

# 開発サーバーを起動
npm run serve
```

### データベースの操作

Dockerコンテナ内のPostgreSQLに接続：

```bash
docker compose exec db psql -U postgres -d minnaboard
```

### テスト

リポジトリのルートで `python -m unittest discover -s backend -v` を実行すると、SQLite を使ってAPIを検証できます。PostgreSQL 向けの移行テストは、使い捨ての `minnaboard_test` データベースを `TEST_DATABASE_URL` に指定すると実行されます。

## プロジェクト構造

```
MinnaBoardHub/
├── docker-compose.yml      # Docker Compose設定
├── README.md               # このファイル
├── backend/
│   ├── Dockerfile          # バックエンド用Dockerfile
│   ├── app.py              # Flaskアプリケーション
│   └── requirements.txt    # Python依存関係
└── frontend/
    ├── Dockerfile          # フロントエンド用Dockerfile
    ├── package.json        # Node.js依存関係
    ├── public/             # 静的ファイル
    └── src/
        ├── main.js         # エントリーポイント
        ├── App.vue         # メインコンポーネント
        ├── router/         # ルーティング設定
        └── views/          # ページコンポーネント
```

## トラブルシューティング

### ポートが既に使用されている場合

`docker-compose.yml`のポート番号を変更してください。

### データベース接続エラー

1. データベースコンテナが正常に起動しているか確認：
   ```bash
   docker compose ps
   ```

2. データベースのログを確認：
   ```bash
   docker compose logs db
   ```

### コンテナの再ビルド

変更を反映するために、コンテナを再ビルド：

```bash
docker compose down
docker compose up --build
```

### データの削除

データベースのデータを削除する場合：

```bash
docker compose down -v
```

## ライセンス

このプロジェクトはMITライセンスの下で公開されています。

