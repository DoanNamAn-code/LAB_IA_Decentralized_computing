import csv
import glob
import hashlib
import json
import math
import os
import shutil
import sqlite3
import threading
import time
from datetime import datetime, timedelta

import cv2
import numpy as np
import paho.mqtt.client as mqtt
from flask import Flask, jsonify, render_template, request, send_file, send_from_directory

# ===== CẤU HÌNH HỆ THỐNG =====
BROKER_HOST = "127.0.0.1"
BROKER_PORT = 1883
HTTP_PORT   = 5000

TOPIC_TELEMETRY = "esp32/cam/telemetry"
TOPIC_STATUS    = "esp32/cam/status"
TOPIC_CMD       = "esp32/cam/cmd"
TOPIC_OTA       = "esp32/cam/ota"

BASE_DIR   = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(BASE_DIR, "models")
OTA_DIR    = os.path.join(BASE_DIR, "models_ota")
STORE_DIR  = os.path.join(BASE_DIR, "storage")
PHOTOS_DIR = os.path.join(STORE_DIR, "photos")
DB_PATH    = os.path.join(STORE_DIR, "pipeline.db")
BASE_MODEL = os.path.join(MODELS_DIR, "person_detect_int8.tflite")

# --- TẦNG 4: CHÍNH SÁCH CHỐNG TRÀN 24/7 ---
DISTILL_THRESHOLD      = 5       # Đủ 5 mẫu HARD_ERROR -> tự chạy Distillation & Push OTA
MAX_DB_ROWS            = 50000   # Trần cứng số dòng SQLite
DB_RETENTION_DAYS      = 7       # Tự xóa log cũ hơn 7 ngày (trừ mẫu lỗi chờ distill)
CSV_RETENTION_DAYS     = 30      # Xoay vòng REPORT_YYYY-MM-DD.CSV, giữ tối đa 30 ngày
MAX_PHOTOS_ON_DISK     = 1000    # Trần cứng số ảnh lưu trong storage/photos/
CLEANUP_EVERY_N_WRITES = 50      # Chạy kiểm tra dọn dẹp sau mỗi 50 bản ghi

for d in (MODELS_DIR, OTA_DIR, STORE_DIR, PHOTOS_DIR):
    os.makedirs(d, exist_ok=True)

app = Flask(__name__)
db_lock = threading.Lock()
distill_lock = threading.Lock()
write_counter = 0

runtime_state = {
    "broker_connected": False,
    "esp32_status": "OFFLINE",
    "current_model_version": 1,
    "distilling": False,
    "last_ota_event": "Chua co",
}


# ===== LARGE MODEL (TEACHER) =====
class LargeModelTeacher:
    def __init__(self):
        self.hog = cv2.HOGDescriptor()
        self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def predict(self, gray_img: np.ndarray) -> tuple[str, float]:
        up = cv2.resize(gray_img, (320, 240), interpolation=cv2.INTER_LINEAR)
        rects, weights = self.hog.detectMultiScale(
            up, winStride=(8, 8), padding=(8, 8), scale=1.05
        )
        if len(rects) > 0:
            max_w = float(np.max(weights))
            prob = 1.0 / (1.0 + math.exp(-max_w))
            return "person", round(min(max(prob, 0.60), 0.99), 3)
        return "non_person", 0.88


teacher_model = LargeModelTeacher()


# ===== DATABASE (SQLITE WAL) + DAILY ROTATING REPORT.CSV =====
CSV_HEADERS = [
    "id", "timestamp", "device_id", "channel",
    "edge_label", "edge_conf", "large_label", "large_conf", "final_label",
    "match_edge", "need_distill", "time_solving_ms", "time_transfer_ms",
    "photo_bright", "photo_sharpness", "photo_file", "model_version",
]


def get_db_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, timeout=10.0)
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    return conn


def get_today_csv_path() -> str:
    day_str = datetime.now().strftime("%Y-%m-%d")
    path = os.path.join(STORE_DIR, f"REPORT_{day_str}.CSV")
    if not os.path.exists(path):
        with open(path, "w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(CSV_HEADERS)
    return path


def init_db():
    with db_lock:
        conn = get_db_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                device_id TEXT,
                channel TEXT,
                edge_label TEXT,
                edge_conf REAL,
                large_label TEXT,
                large_conf REAL,
                final_label TEXT,
                match_edge INTEGER,
                need_distill INTEGER,
                distilled INTEGER DEFAULT 0,
                time_solving_ms REAL,
                time_transfer_ms REAL,
                photo_bright REAL,
                photo_sharpness REAL,
                photo_file TEXT,
                model_version INTEGER
            )
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(timestamp);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_events_distill ON events(need_distill, distilled);")
        conn.commit()
        conn.close()
        get_today_csv_path()


def enforce_storage_quotas_locked(conn: sqlite3.Connection):
    """Dọn dẹp DB, ảnh và CSV cũ (được gọi bên trong db_lock)."""
    # 1. Xóa các bản ghi DB cũ hơn DB_RETENTION_DAYS (bảo vệ mẫu lỗi chưa distill)
    cutoff_ts = (datetime.now() - timedelta(days=DB_RETENTION_DAYS)).strftime("%Y-%m-%d %H:%M:%S")
    cur_old = conn.execute("""
        DELETE FROM events
        WHERE timestamp < ? AND (need_distill = 0 OR distilled = 1)
    """, (cutoff_ts,))
    deleted_db = cur_old.rowcount

    # 2. Khóa trần cứng MAX_DB_ROWS
    total_rows = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
    if total_rows > MAX_DB_ROWS:
        overflow = total_rows - MAX_DB_ROWS
        cur_cap = conn.execute("""
            DELETE FROM events WHERE id IN (
                SELECT id FROM events
                WHERE need_distill = 0 OR distilled = 1
                ORDER BY id ASC LIMIT ?
            )
        """, (overflow,))
        deleted_db += cur_cap.rowcount

    # 3. Khóa trần cứng MAX_PHOTOS_ON_DISK (không xóa ảnh của mẫu lỗi đang chờ distill)
    protected_photos = {
        row[0] for row in conn.execute(
            "SELECT photo_file FROM events WHERE need_distill = 1 AND distilled = 0 AND photo_file != ''"
        ).fetchall()
    }
    photo_files = [
        os.path.join(PHOTOS_DIR, f) for f in os.listdir(PHOTOS_DIR)
        if f.lower().endswith(".jpg")
    ]
    deleted_photos = 0
    if len(photo_files) > MAX_PHOTOS_ON_DISK:
        photo_files.sort(key=os.path.getmtime)  # Cũ nhất xóa trước
        need_remove = len(photo_files) - MAX_PHOTOS_ON_DISK
        for p in photo_files:
            if need_remove <= 0:
                break
            if os.path.basename(p) in protected_photos:
                continue
            try:
                os.remove(p)
                deleted_photos += 1
                need_remove -= 1
            except OSError:
                pass

    # 4. Xóa các file REPORT_YYYY-MM-DD.CSV cũ hơn CSV_RETENTION_DAYS
    cutoff_day = (datetime.now() - timedelta(days=CSV_RETENTION_DAYS)).strftime("%Y-%m-%d")
    deleted_csv = 0
    for csv_file in glob.glob(os.path.join(STORE_DIR, "REPORT_*.CSV")):
        name = os.path.basename(csv_file)
        day_part = name.replace("REPORT_", "").replace(".CSV", "")
        if len(day_part) == 10 and day_part < cutoff_day:
            try:
                os.remove(csv_file)
                deleted_csv += 1
            except OSError:
                pass

    if deleted_db or deleted_photos or deleted_csv:
        print(
            f"[CLEANUP] Da don dep chong tran: "
            f"DB=-{deleted_db} dong | Photos=-{deleted_photos} anh | CSV=-{deleted_csv} file"
        )


def save_event(record: dict) -> int:
    global write_counter
    with db_lock:
        conn = get_db_conn()
        cur = conn.execute("""
            INSERT INTO events (
                timestamp, device_id, channel,
                edge_label, edge_conf, large_label, large_conf, final_label,
                match_edge, need_distill, distilled,
                time_solving_ms, time_transfer_ms,
                photo_bright, photo_sharpness, photo_file, model_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
        """, (
            record["timestamp"], record["device_id"], record["channel"],
            record["edge_label"], record["edge_conf"],
            record["large_label"], record["large_conf"], record["final_label"],
            record["match_edge"], record["need_distill"],
            record["time_solving_ms"], record["time_transfer_ms"],
            record["photo_bright"], record["photo_sharpness"],
            record["photo_file"], record["model_version"],
        ))
        row_id = cur.lastrowid

        write_counter += 1
        if write_counter % CLEANUP_EVERY_N_WRITES == 0:
            enforce_storage_quotas_locked(conn)

        conn.commit()
        conn.close()

        # Ghi nối tiếp vào file CSV xoay vòng của ngày hôm nay
        csv_path = get_today_csv_path()
        with open(csv_path, "a", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow([
                row_id, record["timestamp"], record["device_id"], record["channel"],
                record["edge_label"], record["edge_conf"],
                record["large_label"], record["large_conf"], record["final_label"],
                record["match_edge"], record["need_distill"],
                record["time_solving_ms"], record["time_transfer_ms"],
                record["photo_bright"], record["photo_sharpness"],
                record["photo_file"], record["model_version"],
            ])
        return row_id


def count_pending_hard_errors() -> int:
    with db_lock:
        conn = get_db_conn()
        cnt = conn.execute(
            "SELECT COUNT(*) FROM events WHERE need_distill = 1 AND distilled = 0"
        ).fetchone()[0]
        conn.close()
        return cnt


def periodic_cleanup_loop():
    while True:
        time.sleep(600)  # Quét định kỳ mỗi 10 phút
        with db_lock:
            conn = get_db_conn()
            enforce_storage_quotas_locked(conn)
            conn.commit()
            conn.close()


# ===== LUỒNG DISTILLATION & PHÁT LỆNH OTA QUA MQTT =====
def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            h.update(chunk)
    return h.hexdigest()


def run_distillation_async(trigger_reason: str = "auto"):
    if not distill_lock.acquire(blocking=False):
        return

    def worker():
        try:
            runtime_state["distilling"] = True
            print(f"[DISTILL] Bat dau chiet xuat tri thuc ({trigger_reason})...")
            time.sleep(2.5)

            new_ver = runtime_state["current_model_version"] + 1
            out_name = f"person_detect_v{new_ver}.tflite"
            out_path = os.path.join(OTA_DIR, out_name)

            if os.path.exists(BASE_MODEL):
                shutil.copyfile(BASE_MODEL, out_path)
            else:
                with open(out_path, "wb") as f:
                    f.write(f"MOCK_TFLITE_MODEL_V{new_ver}_{time.time()}".encode("utf-8"))

            digest = sha256_file(out_path)

            with db_lock:
                conn = get_db_conn()
                conn.execute("UPDATE events SET distilled = 1 WHERE need_distill = 1 AND distilled = 0")
                conn.commit()
                conn.close()

            runtime_state["current_model_version"] = new_ver
            ota_payload = {
                "model_version": new_ver,
                "filename": out_name,
                "url": f"http://127.0.0.1:{HTTP_PORT}/api/ota/{out_name}",
                "sha256": digest,
                "size_bytes": os.path.getsize(out_path),
            }
            mqtt_client.publish(TOPIC_OTA, json.dumps(ota_payload), qos=1)
            runtime_state["last_ota_event"] = f"v{new_ver} ({datetime.now().strftime('%H:%M:%S')})"
            print(f"[OTA] Da day lenh cap nhat {out_name} (SHA256={digest[:12]}...) qua MQTT!")
        finally:
            runtime_state["distilling"] = False
            distill_lock.release()

    threading.Thread(target=worker, daemon=True).start()


# ===== MQTT CLIENT KẾT NỐI VÀO MINI BROKER =====
def create_mqtt_client(client_id: str):
    if hasattr(mqtt, "CallbackAPIVersion"):
        return mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    return mqtt.Client(client_id=client_id)


def on_connect(client, userdata, flags, reason_code, properties=None):
    runtime_state["broker_connected"] = True
    client.subscribe([(TOPIC_TELEMETRY, 0), (TOPIC_STATUS, 0)])
    print(f"[SERVER][MQTT] Da ket noi Mini Broker ({BROKER_HOST}:{BROKER_PORT})")


def on_disconnect(client, userdata, *args, **kwargs):
    runtime_state["broker_connected"] = False
    print("[SERVER][MQTT] Mat ket noi Broker!")


def on_message(client, userdata, msg):
    recv_ts_ms = time.time() * 1000.0
    topic = msg.topic
    text = msg.payload.decode("utf-8", errors="replace")

    if topic == TOPIC_STATUS:
        runtime_state["esp32_status"] = text.strip()
        return

    if topic == TOPIC_TELEMETRY:
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return
        if data.get("sent_to_server", False):
            return

        sent_ts_ms = float(data.get("sent_ts_ms", recv_ts_ms))
        time_transfer_ms = round(max(0.1, recv_ts_ms - sent_ts_ms), 2)
        photo_bright = round(float(data.get("photo_bright", -1.0)), 2)
        photo_sharpness = round(float(data.get("photo_sharpness", -1.0)), 2)
        channel = data.get("channel_hint", "MQTT_HIGH_CONF")

        save_event({
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "device_id": data.get("device_id", "esp32_sim"),
            "channel": channel,
            "edge_label": data.get("label", ""),
            "edge_conf": float(data.get("conf", 0.0)),
            "large_label": "-",
            "large_conf": 0.0,
            "final_label": data.get("label", ""),
            "match_edge": 1,
            "need_distill": 0,
            "time_solving_ms": float(data.get("time_solving_ms", 0.0)),
            "time_transfer_ms": time_transfer_ms,
            "photo_bright": photo_bright,
            "photo_sharpness": photo_sharpness,
            "photo_file": "",
            "model_version": int(data.get("model_version", 1)),
        })
        print(
            f"[SERVER][{channel}] {data.get('label')} ({data.get('conf')}) | "
            f"Solve={data.get('time_solving_ms')}ms Transfer={time_transfer_ms}ms | "
            f"Bright={photo_bright} Sharp={photo_sharpness}"
        )


mqtt_client = create_mqtt_client("pc_sbc_server")
mqtt_client.on_connect = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message = on_message


# ===== HTTP ENDPOINTS =====
@app.route("/")
def dashboard():
    return render_template("dashboard.html")


@app.route("/api/infer_hard", methods=["POST"])
def infer_hard():
    recv_ts_ms = time.time() * 1000.0
    if "photo" not in request.files:
        return jsonify({"error": "Missing photo"}), 400

    raw_bytes = request.files["photo"].read()
    device_id = request.form.get("device_id", "esp32_sim")
    edge_label = request.form.get("edge_label", "unknown")
    edge_conf = float(request.form.get("edge_conf", 0.0))
    time_solving_ms = float(request.form.get("time_solving_ms", 0.0))
    sent_ts_ms = float(request.form.get("sent_ts_ms", recv_ts_ms))
    reason = request.form.get("reason", "low_conf")
    model_version = int(request.form.get("model_version", 1))
    width = int(request.form.get("width", 160))
    height = int(request.form.get("height", 120))

    time_transfer_ms = round(max(1.0, recv_ts_ms - sent_ts_ms), 2)

    if len(raw_bytes) == width * height:
        gray = np.frombuffer(raw_bytes, dtype=np.uint8).reshape((height, width))
    else:
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        gray = cv2.imdecode(arr, cv2.IMREAD_GRAYSCALE)
        if gray is None:
            return jsonify({"error": "Cannot decode image"}), 400

    photo_bright = round(float(np.mean(gray)), 2)
    photo_sharpness = round(float(cv2.Laplacian(gray, cv2.CV_64F).var()), 2)

    large_label, large_conf = teacher_model.predict(gray)
    match_edge = 1 if (edge_label == large_label) else 0
    need_distill = 0 if match_edge else 1
    final_label = large_label if reason == "low_conf" else edge_label

    fname = f"{datetime.now().strftime('%Y%m%d_%H%M%S_%f')}_{reason}.jpg"
    cv2.imwrite(os.path.join(PHOTOS_DIR, fname), gray)

    channel_tag = "HTTP_LOW_CONF" if reason == "low_conf" else "HTTP_5PCT_AUDIT"
    save_event({
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "device_id": device_id,
        "channel": channel_tag,
        "edge_label": edge_label,
        "edge_conf": round(edge_conf, 3),
        "large_label": large_label,
        "large_conf": large_conf,
        "final_label": final_label,
        "match_edge": match_edge,
        "need_distill": need_distill,
        "time_solving_ms": round(time_solving_ms, 2),
        "time_transfer_ms": time_transfer_ms,
        "photo_bright": photo_bright,
        "photo_sharpness": photo_sharpness,
        "photo_file": fname,
        "model_version": model_version,
    })

    print(
        f"[SERVER][{channel_tag}] Edge={edge_label}({edge_conf:.2f}) | "
        f"Large={large_label}({large_conf:.2f}) | Match={bool(match_edge)} | "
        f"Bright={photo_bright} Sharp={photo_sharpness} Transfer={time_transfer_ms}ms"
    )

    pending_errors = count_pending_hard_errors()
    if pending_errors >= DISTILL_THRESHOLD:
        run_distillation_async(f"du {pending_errors} mau HARD_ERROR")

    return jsonify({
        "final_label": final_label,
        "large_label": large_label,
        "large_conf": large_conf,
        "match_edge": bool(match_edge),
        "pending_hard_errors": pending_errors,
        "model_version": runtime_state["current_model_version"],
    })


@app.route("/api/ota/<path:filename>")
def download_ota(filename):
    return send_from_directory(OTA_DIR, filename, as_attachment=True)


@app.route("/photos/<path:filename>")
def serve_photo(filename):
    return send_from_directory(PHOTOS_DIR, filename)


@app.route("/api/report.csv")
def download_csv():
    today_csv = get_today_csv_path()
    return send_file(today_csv, as_attachment=True, download_name=os.path.basename(today_csv))


@app.route("/api/cmd/capture", methods=["POST"])
def cmd_capture():
    mqtt_client.publish(TOPIC_CMD, "CAPTURE", qos=0)
    return jsonify({"ok": True})


@app.route("/api/cmd/distill", methods=["POST"])
def cmd_distill():
    run_distillation_async("kich hoat thu cong tu Web")
    return jsonify({"ok": True})


@app.route("/api/state")
def api_state():
    with db_lock:
        conn = get_db_conn()
        conn.row_factory = sqlite3.Row
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM events ORDER BY id DESC LIMIT 20"
        ).fetchall()]
        total = conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]
        high_conf = conn.execute(
            "SELECT COUNT(*) FROM events WHERE channel IN ('MQTT_HIGH_CONF', 'MQTT_THROTTLED')"
        ).fetchone()[0]
        low_conf = conn.execute(
            "SELECT COUNT(*) FROM events WHERE channel = 'HTTP_LOW_CONF'"
        ).fetchone()[0]
        pending_err = conn.execute(
            "SELECT COUNT(*) FROM events WHERE need_distill = 1 AND distilled = 0"
        ).fetchone()[0]
        latest_photo_row = conn.execute(
            "SELECT * FROM events WHERE photo_file != '' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        conn.close()

    return jsonify({
        "status": runtime_state,
        "stats": {
            "total": total,
            "high_conf": high_conf,
            "low_conf": low_conf,
            "pending_hard_errors": pending_err,
            "distill_threshold": DISTILL_THRESHOLD,
        },
        "latest_photo": dict(latest_photo_row) if latest_photo_row else None,
        "events": rows,
    })


if __name__ == "__main__":
    init_db()
    with db_lock:
        conn = get_db_conn()
        enforce_storage_quotas_locked(conn)
        conn.commit()
        conn.close()
    threading.Thread(target=periodic_cleanup_loop, daemon=True).start()
    mqtt_client.connect_async(BROKER_HOST, BROKER_PORT, 60)
    mqtt_client.loop_start()
    print(f"[SERVER] Dashboard & HTTP API dang chay tai http://127.0.0.1:{HTTP_PORT}")
    app.run(host="0.0.0.0", port=HTTP_PORT, debug=False, use_reloader=False)