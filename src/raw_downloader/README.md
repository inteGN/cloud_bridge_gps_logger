# src/raw_downloader

## 使用前の注意 / Before You Use This Code

このフォルダには、Firebase認証情報や対象ロガーのUIDを安全に扱うための  
**`.env.example`（認証用ダミー版）と `registry.json.example`（対象MCU選定用ダミー版）** が含まれています。  
スクリプトを実行する前に、必ずこれらをコピーして（`.env` および `registry.json` にリネーム）、ご自身の環境に合わせた設定を行ってください。  

Before using this code, please copy and rename the included  
**`.env.example` (credential template) and `registry.json.example` (target MCU selection template)**  
to `.env` and `registry.json`, respectively, and configure your own Firebase credentials and target logger UIDs.  

---

## 機能 / Features

- Firebase Realtime Databaseからのデータリアルタイムダウンロードおよびローカル保存（SSEストリーム対応）
- 対象ロガー（MCU）のUID指定による選択的ダウンロード（`registry.json` で管理）
- 2系統のファイル出力（保存用カレントフォルダ出力、およびリアルタイム閲覧用の任意フォルダ出力）
- タイムスタンプ付加オプション
- シーケンス番号（SEQ）によるセッション自動分離
- プロアクティブ再認証（43分周期での事前トークン更新）
- 親プロセス終了検知によるバックグラウンドプロセスの自動停止（Windows環境向け）

- Real-time data download from Firebase Realtime Database and local file saving (via SSE stream)
- Selective download by specifying target logger (MCU) UIDs (managed via `registry.json`)
- Dual file output streams (current directory for archiving, and a configurable directory for real-time viewing)
- Optional download timestamping
- Automatic session separation based on sequence numbers (SEQ)
- Proactive re-authentication (pre-emptive token refresh every 43 minutes)
- Automatic termination of background processes upon parent process exit (for Windows environments)

---

## 動作確認環境 / Dependencies

- OS    Windows 11
- Python    version 3.14.7
- Required packages    `requests`, `python-dotenv`

---

## License
Copyright (c) 2026 inteGN - MIT License  

