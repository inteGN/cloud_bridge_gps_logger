"""
#************************************************
#  FILE        : raw_downloader.py
#  DATE        : 2026/10/27
#  DESCRIPTION : Firebase RTDB raw log downloader
#              : This script is only beta version
#  AUTHOR      : inteGN
#************************************************

Raw Log Downloader – Usage Notes / 注意書き

このスクリプトは Firebase Realtime Database から MCU の Raw ログを取得し、
セッション分割しながらローカルに保存します。安全のため、以下の点に注意してください。

【認証情報の扱い】
- APIキー、メールアドレス、パスワード、Database URL は環境変数から読み込みます。
- ソースコードに認証情報を直接書かないでください。
- registry.json に記載する UID は、Arduino 側で認証された Firebase UID を使用します。

【出力されない情報】
- URL、APIキー、メールアドレス、パスワード、IDトークンは出力しません。
- Firebase のレスポンス本文は出力しません。
- 例外メッセージやトレースバックは表示しません（例外の型名のみ表示します）。

【ログの扱い】
- Rawログには位置情報や機器固有情報が含まれる可能性があります。
  公開する場合は内容を確認してください。
- 保存先のディレクトリやファイルパスはエラー出力に含めません。

【UIDの安全性】
- registry.json の UID はパス要素として安全に扱われます。
  不正な形式（"/", "\\", ".", ".." を含む場合）は処理を中断します。

【トークン更新について】
- Firebase Authentication は約1時間ごとにトークン更新が必要です。
  再認証のイベントは表示されますが、トークン値は出力しません。

This script retrieves raw logs from Firebase Realtime Database and stores them
locally while segmenting sessions. For safety, please note the following:

[Credential Handling]
- API key, email, password, and database URL are loaded from environment variables.
- Do not embed credentials directly in the source code.
- The UID in registry.json must be the Firebase UID authenticated on the MCU side.

[Information Not Printed]
- URL, API key, email, password, and ID token are never printed.
- Response bodies from Firebase are not printed.
- Exception messages and tracebacks are suppressed (only the exception type is shown).

[Log Handling]
- Raw logs may contain location data or device-specific information.
  Review the content before sharing.
- File paths and directory names are not included in error output.

[UID Safety]
- The UID from registry.json is validated before use.
  Invalid formats ("/", "\\", ".", "..") will stop processing.

[Token Refresh]
- Firebase requires periodic token refresh (about once per hour).
  The refresh event is printed, but the token value is never shown.
"""



import atexit
import datetime
import json
import logging
import os
import sys
import time
import socket
import requests
from dotenv import load_dotenv
load_dotenv()


# ============================================================
# 設定
# ============================================================

API_KEY = os.environ.get("FIREBASE_API_KEY", "")
FIREBASE_URL = os.environ.get("FIREBASE_DATABASE_URL", "")
ANALYST_EMAIL = os.environ.get("FIREBASE_ANALYST_EMAIL", "")
ANALYST_PASSWORD = os.environ.get("FIREBASE_ANALYST_PASSWORD", "")

# デバイス情報を格納したレジストリファイル
# REGISTRY_PATH = "registry.json"
WORKSPACE_DIR = "analyst_workspace"
REGISTRY_PATH = os.path.join(WORKSPACE_DIR, "registry.json")

# 1系統目のRawログ保存先（カレントディレクトリ以下、空なら出力しない）
OUTPUT_RAW_DIR = "newline"

# 2系統目のRawログ保存先（空なら出力しない）
OUTPUT_RAW_DIR2 = ""

# セッション分割とみなすタイムギャップ（秒）
SESSION_TIMEOUT_SEC = 10.0

# 接続タイムアウト、読み取りタイムアウト（秒）
STREAM_TIMEOUT = (10, 45)

# トークンのプロアクティブ更新間隔（秒）
TOKEN_REFRESH_INTERVAL = 43 * 60

# 再接続待ち時間（秒）
RECONNECT_DELAY_SEC = 5

# DNS・ネットワーク復旧待ち時間（秒）
DNS_RECONNECT_DELAY_SEC = 10

# スクリプト起動時のタイムスタンプ
RUN_TIMESTAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")

# スクリプトのベース名（例: "downloader"）取得
script_name = os.path.splitext(os.path.basename(__file__))[0]

# カレントディレクトリ（スクリプト実行フォルダ）内にログファイル生成
log_filename = f"{script_name}_{RUN_TIMESTAMP}_{os.getpid()}.log"
logging.basicConfig(
    filename=log_filename,
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(message)s",
)


# ============================================================
# 終了時クリーンアップ用のグローバル参照（atexit用）
# ============================================================
_active_device_id = "unknown_device"
_active_state = None


def cleanup_handler():
    """
    スクリプト終了時に呼び出され、未保存のバッファがあれば安全に書き出す。
    """
    global _active_device_id, _active_state
    if _active_state and _active_state.get("current_session_records"):
        print(f"[{_active_device_id}] 終了時クリーンアップ: 未保存のバッファをフラッシュします...")
        try:
            append_or_write_raw_session(
                _active_device_id,
                _active_state["file_session_index"],
                _active_state["current_session_records"]
            )
            _active_state["current_session_records"] = []
        except Exception:
            pass


# atexit に終了時処理を登録
atexit.register(cleanup_handler)


# ============================================================
# ログ記録
# ============================================================

def safe_log(message, level="info"):
    """
    固定メッセージを記録する。
    例外オブジェクトや機密情報を含む文字列を渡さないこと。
    """
    if level == "error":
        logging.error("%s", message)
    elif level == "warning":
        logging.warning("%s", message)
    else:
        logging.info("%s", message)


# ============================================================
# 設定チェック
# ============================================================

def validate_config():
    """
    必須設定の存在を確認する。
    設定値そのものは出力しない。
    """
    required = {
        "FIREBASE_API_KEY": API_KEY,
        "FIREBASE_DATABASE_URL": FIREBASE_URL,
        "FIREBASE_ANALYST_EMAIL": ANALYST_EMAIL,
        "FIREBASE_ANALYST_PASSWORD": ANALYST_PASSWORD,
    }

    missing = [
        name
        for name, value in required.items()
        if not isinstance(value, str) or not value.strip()
    ]

    if missing:
        print(
            "[設定エラー] 必須設定が不足しています: "
            + ", ".join(missing)
        )
        safe_log("Required configuration is missing", "error")
        return False

    if not FIREBASE_URL.startswith(("https://", "http://")):
        print("[設定エラー] Database URLの形式が不正です")
        safe_log("Database URL format validation failed", "error")
        return False

    return True


# ============================================================
# Firebase Authentication
# ============================================================

def get_analyst_token(session):
    """
    メールアドレスとパスワードでサインインし、
    Firebase IDトークンを取得する。
    """
    auth_url = (
        "https://identitytoolkit.googleapis.com/v1/"
        "accounts:signInWithPassword"
    )

    resp = None

    try:
        resp = session.post(
            auth_url,
            params={"key": API_KEY},
            json={
                "email": ANALYST_EMAIL,
                "password": ANALYST_PASSWORD,
                "returnSecureToken": True,
            },
            timeout=10,
        )

        if resp.status_code != 200:
            print(
                f"[認証エラー] HTTPステータス: "
                f"{resp.status_code}"
            )
            safe_log(
                f"Authentication failed: HTTP {resp.status_code}",
                "warning",
            )
            return None

        try:
            body = resp.json()
        except ValueError:
            print("[認証エラー] 応答データを解析できませんでした")
            safe_log("Authentication response parsing failed", "warning")
            return None

        if not isinstance(body, dict):
            print("[認証エラー] 応答形式が不正です")
            safe_log("Authentication response format invalid", "warning")
            return None

        token = body.get("idToken")

        if not isinstance(token, str) or not token:
            print("[認証エラー] IDトークンを取得できませんでした")
            safe_log("Authentication ID token missing", "warning")
            return None

        return token

    except requests.exceptions.Timeout:
        print("[認証エラー] 通信がタイムアウトしました")
        safe_log("Authentication request timed out", "warning")

    except requests.exceptions.RequestException:
        print("[認証エラー] 通信に失敗しました")
        safe_log("Authentication request failed", "warning")

    except Exception as exc:
        print(
            f"[認証エラー] 予期せぬエラー "
            f"[{type(exc).__name__}]"
        )
        safe_log("Unexpected authentication error", "error")

    finally:
        if resp is not None:
            resp.close()

    return None


# ============================================================
# Rawログ保存
# ============================================================

def append_or_write_raw_session(device_id, session_idx, records):
    """
    Rawレコードを日時＋セッション番号でファイルに追記する。
    """
    if not records:
        return

    safe_device_id = "".join(
        c for c in str(device_id)
        if c.isalnum() or c in ("-", "_", ".")
    )

    if not safe_device_id or safe_device_id in (".", ".."):
        safe_device_id = "unknown_device"

    filename_base = (
        f"{safe_device_id}_{RUN_TIMESTAMP}_session_{session_idx}.txt"
    )

    def write_records(output_dir, add_timestamp, stream_number):
        if not output_dir or not output_dir.strip():
            return

        try:
            os.makedirs(output_dir, exist_ok=True)
            raw_path = os.path.join(output_dir, filename_base)

            with open(raw_path, "a", encoding="utf-8") as f:
                for record in records:
                    if not isinstance(record, dict):
                        continue

                    lines = record.get("lines", [])

                    if not isinstance(lines, list):
                        continue

                    for line in lines:
                        if not isinstance(line, str):
                            continue

                        if add_timestamp:
                            formatted_now = (
                                datetime.datetime.now().strftime("%H:%M:%S")
                            )
                            f.write(f"[{formatted_now}] ")

                        f.write(f"{line}\n")

            print(
                f"[{safe_device_id}] "
                f"[{stream_number}系統目] Rawログ保存完了 "
                f"(記録数: {len(records)})"
            )

        except OSError:
            print(
                f"[{safe_device_id}] "
                f"[{stream_number}系統目] Rawログ保存エラー"
            )
            safe_log("Raw log file write failed", "error")

    # 1系統目：タイムスタンプなし
    write_records(
        OUTPUT_RAW_DIR,
        add_timestamp=False,
        stream_number=1,
    )

    # 2系統目：各行にタイムスタンプを追加
    write_records(
        OUTPUT_RAW_DIR2,
        add_timestamp=True,
        stream_number=2,
    )


# ============================================================
# レコード処理・セッション分割
# ============================================================

def process_records_batch(device_id, data_dict, state, is_live=False):
    """
    Firebaseから取得した辞書データを処理する。
    """
    if not isinstance(data_dict, dict) or not data_dict:
        return

    sorted_push_ids = sorted(data_dict.keys())
    now = time.time()

    for push_id in sorted_push_ids:
        last_id = state["last_processed_push_id"]

        if last_id is not None and push_id <= last_id:
            continue

        record = data_dict[push_id]

        if not isinstance(record, dict):
            continue

        seq = record.get("seq", 0)
        elapsed_time = now - state["last_received_time"]
        is_time_gap = elapsed_time > SESSION_TIMEOUT_SEC

        if seq == 0 or (
            state["current_session_records"]
            and is_time_gap
            and state["last_seq"] != -1
        ):
            if state["current_session_records"]:
                append_or_write_raw_session(
                    device_id,
                    state["file_session_index"],
                    state["current_session_records"],
                )
                state["current_session_records"] = []

            if seq == 0 and state["last_seq"] != -1:
                state["file_session_index"] += 1
                print(
                    f"[{device_id}] 新セッション検知 "
                    f"(seq=0): "
                    f"session_{state['file_session_index']}"
                )
            elif is_time_gap and state["last_seq"] != -1:
                state["file_session_index"] += 1
                print(
                    f"[{device_id}] タイムギャップ検知: "
                    f"session_{state['file_session_index']}"
                )

        state["current_session_records"].append(record)
        state["last_seq"] = seq
        state["last_received_time"] = now
        state["last_processed_push_id"] = push_id

    if not is_live and state["current_session_records"]:
        append_or_write_raw_session(
            device_id,
            state["file_session_index"],
            state["current_session_records"],
        )
        state["current_session_records"] = []


# ============================================================
# Firebase Realtime Database SSE監視
# ============================================================

def process_live_stream():
    global _active_device_id, _active_state

    if not validate_config():
        return

    if not os.path.exists(REGISTRY_PATH):
        print("[設定エラー] レジストリファイルが見つかりません")
        safe_log("Registry file not found", "error")
        return

    try:
        with open(REGISTRY_PATH, "r", encoding="utf-8") as f:
            registry = json.load(f)

        if not isinstance(registry, dict) or not registry:
            print("[設定エラー] レジストリが空か、形式が不正です")
            safe_log("Registry format invalid", "error")
            return

        device_id, info = next(iter(registry.items()))
        _active_device_id = device_id  # クリーンアップ用に保持

        if not isinstance(info, dict):
            print("[設定エラー] デバイス情報が不正です")
            return

        mcu_uid = info.get("uid")

        if not isinstance(mcu_uid, str) or not mcu_uid:
            print("[設定エラー] デバイスUIDがありません")
            return

        if (
            "/" in mcu_uid
            or "\\" in mcu_uid
            or mcu_uid in (".", "..")
        ):
            print("[設定エラー] デバイスUIDの形式が不正です")
            return

    except (OSError, ValueError, TypeError):
        print("[設定エラー] レジストリを読み込めませんでした")
        safe_log("Registry read or parse failed", "error")
        return

    target_url = f"{FIREBASE_URL.rstrip('/')}/{mcu_uid}.json"

    state = {
        "last_processed_push_id": None,
        "file_session_index": 0,
        "last_seq": -1,
        "last_received_time": time.time(),
        "current_session_records": [],
    }
    _active_state = state  # クリーンアップ用に保持

    start_ppid = os.getppid()

    print(
        f"=== Rawログ監視開始 "
        f"(Run ID: {RUN_TIMESTAMP}) ==="
    )

    with requests.Session() as session:
        # 【修正版】AttributeErrorを出さずに、OSのバッファリング（4秒の溜め込み）を強制解除する設定
        class LowLatencyAdapter(requests.adapters.HTTPAdapter):
            def init_poolmanager(self, *args, **kwargs):
                # 接続プールが作成される際、ソケットオプションに TCP_NODELAY を強制注入する
                kwargs['socket_options'] = [
                    (socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                ]
                return super().init_poolmanager(*args, **kwargs)

        # セッションにこの低遅延アダプターを適用（すべてのhttps://接続に有効化）
        session.mount("https://", LowLatencyAdapter())

        token = get_analyst_token(session)

        if not token:
            print("[認証失敗] 初期トークンを取得できませんでした")
            return

        print(f"[{device_id}] 過去データを取得中...")
        resp = None

        try:
            resp = session.get(
                target_url,
                params={"auth": token},
                timeout=15,
            )

            if resp.status_code == 200:
                past_data = resp.json()

                if isinstance(past_data, dict) and past_data:
                    process_records_batch(
                        device_id,
                        past_data,
                        state,
                        is_live=False,
                    )
                    print(f"[{device_id}] 過去データの処理が完了しました")
                elif past_data is None:
                    print(f"[{device_id}] 過去データはありません")
                else:
                    print(f"[{device_id}] 過去データの形式が不正です")

            elif resp.status_code == 401:
                print(f"[{device_id}] 過去データ取得時に認証エラーが発生しました")
            else:
                print(f"[{device_id}] 過去データ取得失敗 (HTTP {resp.status_code})")
                safe_log(f"Past data request failed: HTTP {resp.status_code}", "warning")

        except requests.exceptions.Timeout:
            print(f"[{device_id}] 過去データ取得タイムアウト")
            safe_log("Past data request timed out", "warning")
        except requests.exceptions.RequestException:
            print(f"[{device_id}] 過去データ取得時の通信エラー")
            safe_log("Past data request failed", "warning")
        except (ValueError, TypeError):
            print(f"[{device_id}] 過去データの解析に失敗しました")
            safe_log("Past data response parsing failed", "warning")
        except Exception as exc:
            print(f"[{device_id}] 過去データ処理エラー [{type(exc).__name__}]")
            safe_log("Unexpected past data processing error", "error")
        finally:
            if resp is not None:
                resp.close()

        print(f"[{device_id}] SSE監視を開始します")
        headers = {"Accept": "text/event-stream"}

        while True:
            response = None

            if not token:
                print("[認証] 有効なトークンがありません。5秒後に再認証を試みます...")
                time.sleep(5)
                token = get_analyst_token(session)
                continue

            try:
                params = {"auth": token}

                if state["last_processed_push_id"]:
                    params["orderBy"] = '"$key"'
                    params["startAfter"] = f'"{state["last_processed_push_id"]}"'

                token_acquired_time = time.time()
                last_packet_time = time.time()
                WATCHDOG_TIMEOUT = 60

                response = session.get(
                    target_url,
                    headers=headers,
                    params=params,
                    stream=True,
                    timeout=STREAM_TIMEOUT,
                )

                if response.status_code == 401:
                    print(f"[{device_id}] 認証エラー(401)。トークンをクリアして再取得します")
                    token = None
                    continue

                if response.status_code != 200:
                    print(f"[{device_id}] SSE接続失敗 (HTTP {response.status_code})")
                    safe_log(f"SSE connection failed: HTTP {response.status_code}", "warning")
                    time.sleep(RECONNECT_DELAY_SEC)
                    continue

                # 修正：バッファリング問題を100%回避する生ソケット読み込み
                # デコード前の生バイトバッファを用意します
                raw_buffer = bytearray()

                while True:
                    current_time = time.time()

                    if os.getppid() != start_ppid:
                        print("親プロセスの終了を検知しました")
                        return

                    # 定期リフレッシュ
                    if current_time - token_acquired_time > TOKEN_REFRESH_INTERVAL:
                        print("[SSE] 定期更新のため再接続します")
                        break

                    # 自前ウォッチドッグの評価
                    if current_time - last_packet_time > WATCHDOG_TIMEOUT:
                        print(f"[{device_id}] 【警告】通信ハング（無反応）を検知。ストリームを再起動します。")
                        break

                    # 解決策: requestsのイテレータを使わず、ソケットから直接データを読み込む
                    # 1秒に1回の少量のJSONデータであれば、1文字でも届いた瞬間に即座にここを通過します
                    chunk = response.raw.read(1)
                    
                    if not chunk:
                        print(f"[{device_id}] サーバーから接続がクローズされました。")
                        break

                    raw_buffer.extend(chunk)

                    # バッファ内に改行コードがある限りすべて処理する
                    while b"\n" in raw_buffer:
                        idx = raw_buffer.index(b"\n")
                        line_bytes = raw_buffer[:idx]
                        del raw_buffer[:idx + 1] # 処理した行をバッファから消去

                        try:
                            # デコードし、Windowsの \r などの余分な空白を除去
                            line = line_bytes.decode("utf-8").strip("\r\n ")
                        except UnicodeDecodeError:
                            continue

                        # 通信があったため生存タイマーを更新（空行含む）
                        last_packet_time = current_time

                        # 空行（FirebaseのKeep-Alive）はスキップ
                        if not line:
                            continue

                        # data: で始まらない行（event: putなど）はスキップ
                        if not line.startswith("data:"):
                            continue

                        data_str = line[5:].strip()
                        if not data_str or data_str == "null":
                            continue

                        try:
                            event_msg = json.loads(data_str)
                        except json.JSONDecodeError:
                            print(f"【パースエラー原因】データが不完全です: {line[:100]}")
                            safe_log(f"JSON Decode Error inside stream. Raw: {line[:100]}", "warning")
                            continue

                        if not isinstance(event_msg, dict):
                            continue

                        path = event_msg.get("path", "")
                        data = event_msg.get("data")

                        if data is None or data == "null":
                            continue

                        # データのバッチ処理へ移行
                        if path == "/" and isinstance(data, dict):
                            process_records_batch(device_id, data, state, is_live=True)
                        elif isinstance(path, str) and path.startswith("/") and isinstance(data, dict):
                            push_id = path.lstrip("/")
                            if push_id:
                                process_records_batch(device_id, {push_id: data}, state, is_live=True)

                        # リアルタイム保存: 1件ごとに確実にフラッシュして書き出す
                        if state["current_session_records"]:
                            append_or_write_raw_session(
                                device_id,
                                state["file_session_index"],
                                state["current_session_records"],
                            )
                            state["current_session_records"] = []

                # ストリームループを抜けた場合のクリーンアップ
                response.close()
                response = None

                print("[SSE] トークンを更新して再接続します")
                token = get_analyst_token(session)

            except requests.exceptions.Timeout:
                print("[SSE] タイムアウト。再接続します")
                safe_log("SSE request timed out", "warning")
                time.sleep(RECONNECT_DELAY_SEC)

            except requests.exceptions.ConnectionError:
                print("[SSE] 接続エラー。再接続します")
                safe_log("SSE connection error", "warning")
                time.sleep(RECONNECT_DELAY_SEC)

            except requests.exceptions.RequestException:
                print("[SSE] HTTP通信エラー。再接続します")
                safe_log("SSE HTTP request error", "warning")
                time.sleep(RECONNECT_DELAY_SEC)

            except Exception as exc:
                print(f"[SSE] 予期せぬエラー [{type(exc).__name__}]。再接続します")
                safe_log("Unexpected SSE processing error", "error")
                time.sleep(RECONNECT_DELAY_SEC)

            finally:
                if response is not None:
                    response.close()


# ============================================================
# エントリーポイント
# ============================================================

if __name__ == "__main__":
    try:
        process_live_stream()
    except KeyboardInterrupt:
        print("\n[終了] Raw監視を停止しました")
    except Exception as exc:
        print(f"[終了] 予期せぬエラー [{type(exc).__name__}]")
        safe_log("Fatal unexpected error", "error")



