# 自動音楽プレイヤー メディアバックエンド

URLの解析、取得、音声抽出・変換を担当する独立FastAPIサービスです。既存のReactフロントエンドは変更していません。利用者自身が取得権限を持ち、取得元の利用条件で許可されたメディアだけを対象にしてください。

## 必要環境

- Python 3.9以上
- FFmpeg（`ffmpeg` コマンドがPATHに存在すること）

## ローカル起動

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn media_backend.main:app --reload --host 127.0.0.1 --port 8000
```

設定は `.env.example` に記載した環境変数で変更できます。`.env` は自動読込しないため、シェルや実行環境から環境変数を渡してください。

## API

- `GET /health` — ヘルスチェック
- `POST /api/media/analyze` — URL解析
- `POST /api/download` — 非同期Job作成（HTTP 202）
- `GET /api/jobs/{job_id}` — 状態・進捗取得
- `GET /api/jobs/{job_id}/file` — 完了ファイル取得
- `GET /docs` — OpenAPI UI

ダウンロード要求例：

```json
{
  "url": "https://example.com/audio.mp3",
  "format": "mp3",
  "quality": "high"
}
```

Job状態は `queued`、`analyzing`、`downloading`、`processing`、`completed`、`failed` のいずれかです。完了出力は設定した保持期間まで利用でき、その後のcleanupでJob用一時ディレクトリごと削除されます。入力・中間ファイルは変換終了時に削除されます。

## テスト

```bash
pytest
```

テストは外部サイトへ接続せず、DNS・HTTP・変換処理をモックまたはローカルデータで検証します。

yt-dlpは内部HTTP transportにもSSRF検査を適用しているため、依存バージョンの上限を設定しています。更新時はテストを通し、transport APIとの互換性を確認してください。

## Docker

```bash
docker build -t auto-music-media-backend .
docker run --rm -p 8000:8000 auto-music-media-backend
```

## セキュリティ上の境界

- HTTP/HTTPS以外、認証情報付きURL、非公開・ループバック・リンクローカル・予約済みIPを拒否します。
- 標準HTTP取得ではリダイレクトごとにDNS解決後のIPを再検証します。
- URLのqueryとfragmentはログへ出しません。
- DRM解除、認証回避、アクセス制限回避は実装していません。
