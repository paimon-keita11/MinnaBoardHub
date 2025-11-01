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

### 2. 環境変数の設定（オプション）

環境変数をカスタマイズする場合は、`.env`ファイルを作成してください：

```env
DB_USER=postgres
DB_PASSWORD=postgres
DB_NAME=minnaboard
CORS_ORIGIN=http://localhost:8080
```

### 3. Docker Composeで起動

```bash
docker-compose up --build
```

初回起動時は、イメージのビルドと依存関係のインストールに時間がかかります。

### 4. アプリケーションへのアクセス

- **フロントエンド**: http://localhost:8080
- **バックエンドAPI**: http://localhost:5000
- **データベース**: localhost:5432

## 使用方法

### スレッドの作成

1. ホームページで「新規スレッド作成」ボタンをクリック
2. タイトル、投稿者名（オプション）、内容を入力
3. 「スレッドを作成」ボタンをクリック

### 返信の投稿

1. スレッド一覧からスレッドをクリックして詳細ページを開く
2. ページ下部のフォームに返信内容を入力
3. 「返信を投稿」ボタンをクリック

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
docker-compose exec db psql -U postgres -d minnaboard
```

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
   docker-compose ps
   ```

2. データベースのログを確認：
   ```bash
   docker-compose logs db
   ```

### コンテナの再ビルド

変更を反映するために、コンテナを再ビルド：

```bash
docker-compose down
docker-compose up --build
```

### データの削除

データベースのデータを削除する場合：

```bash
docker-compose down -v
```

## ライセンス

このプロジェクトはMITライセンスの下で公開されています。

