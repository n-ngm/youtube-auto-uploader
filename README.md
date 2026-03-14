# YouTube Auto Uploader

指定フォルダ内の動画ファイルをYouTubeに順次アップロードするスクリプト。

## セットアップ

### 1. Google Cloud Console

1. [Google Cloud Console](https://console.cloud.google.com/) でプロジェクトを作成
2. 「APIとサービス」→「ライブラリ」→「YouTube Data API v3」を有効化
3. 「APIとサービス」→「OAuth同意画面」を設定
   - ユーザータイプ: **外部**
   - スコープ: `https://www.googleapis.com/auth/youtube.upload`
   - **テストユーザーに自分のGoogleアカウントを追加する**（追加しないと「審査プロセスを完了していません」エラーになる）
4. 「APIとサービス」→「認証情報」→「認証情報を作成」→「OAuthクライアントID」→「デスクトップアプリ」
5. JSONをダウンロードして `client_secrets.json` としてプロジェクトルートに配置
   - 再ダウンロード: 「認証情報」画面で対象のOAuthクライアントIDのダウンロードアイコンをクリック

### 2. 環境構築

```bash
python -m ensurepip
python -m pip install -r requirements.txt
cp .env.example .env
# .env を編集して UPLOAD_FOLDER 等を設定
```

### 3. .env 設定項目

| 変数 | 説明 | デフォルト |
|------|------|-----------|
| `UPLOAD_FOLDER` | アップロード対象の動画フォルダ | (必須) |
| `DEFAULT_PRIVACY` | 公開設定 (`public` / `unlisted` / `private`) | `private` |
| `COMPLETED_FOLDER` | アップロード後の移動先フォルダ（空なら移動しない） | (空) |
| `VIDEO_EXTENSIONS` | 対象の拡張子（カンマ区切り） | `.mp4,.mov,.avi,.mkv,.webm` |

## 使い方

```bash
# 対象ファイルの確認（ドライラン）
python upload.py --dry-run

# アップロード実行
python upload.py

# オプション指定
python upload.py --folder /path/to/videos --privacy unlisted --limit 5
```

初回実行時にブラウザが開きGoogleアカウントの認証を求められる。認証後トークンが `token.pickle` に保存される。

## 注意事項

- テストモードではリフレッシュトークンが **7日で期限切れ** になる。長期運用する場合はOAuth同意画面を本番公開（Google審査が必要）すること
- `client_secrets.json`、`token.pickle`、`.env` は `.gitignore` に含まれており、コミットされない
