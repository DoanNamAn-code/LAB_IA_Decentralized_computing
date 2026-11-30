import base64
import json
import os
import threading
import time
from datetime import datetime

import cv2
import numpy as np
import paho.mqtt.client as mqtt
from flask import Flask, Response, jsonify, render_template

# ==========================================
# CẤU HÌNH MQTT (KHỚP VỚI CODE ESP32-CAM)
# ==========================================
BROKER_HOST = "10.212.215.20"
BROKER_PORT = 1883
TOPIC_IMAGE = "esp32cam/cam01/image"

SAVE_DIR = "captures"
os.makedirs(SAVE_DIR, exist_ok=True)

app = Flask(__name__)

state_lock = threading.Lock()
state = {
    "broker_connected": False,
    "last_rx_time": 0.0,
    "frame_id": 0,
    "device_id": "---",
    "esp_timestamp": "---",
    "resolution": "---",
    "format_name": "JPEG",
    "jpg_bytes_len": 0,
    "json_bytes_len": 0,
    "updated_at": "Chưa có ảnh",
    "jpeg_bytes": None,
}


def decode_esp32cam_json(raw_bytes: bytes):
    """Giải mã JSON chứa ảnh JPEG Base64 từ ESP32-CAM."""
    text = raw_bytes.decode("utf-8")
    data = json.loads(text)

    b64_str = data.get("image", "")
    if not b64_str:
        raise ValueError("Payload JSON thiếu trường 'image'")

    jpg_bytes = base64.b64decode(b64_str)

    # Kiểm tra tính hợp lệ của dữ liệu JPEG
    np_arr = np.frombuffer(jpg_bytes, dtype=np.uint8)
    img = cv2.imdecode(np_arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("Dữ liệu Base64 không phải ảnh JPEG hợp lệ")

    h, w = img.shape[:2]
    info = {
        "device_id": data.get("deviceId", "ESP32-CAM-01"),
        "esp_timestamp": data.get("timestamp", "---"),
        "format_name": data.get("format", "JPEG"),
        "resolution": data.get("resolution", f"{w}x{h}"),
    }
    return jpg_bytes, info


# ==========================================
# XỬ LÝ SỰ KIỆN MQTT
# ==========================================
def on_connect(client, userdata, flags, reason_code, properties=None):
    with state_lock:
        state["broker_connected"] = True
    print(f"[MQTT] Da ket noi Broker (code={reason_code})")
    client.subscribe(TOPIC_IMAGE, qos=0)
    print(f"[MQTT] Dang lang nghe topic: {TOPIC_IMAGE}")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    with state_lock:
        state["broker_connected"] = False
    print("[MQTT] Mat ket noi Broker!")


def on_message(client, userdata, msg):
    if msg.topic != TOPIC_IMAGE:
        return

    raw = msg.payload
    try:
        jpg_bytes, info = decode_esp32cam_json(raw)
    except Exception as e:
        print(f"[WARN] Loi giai ma payload ({len(raw)} B): {e}")
        return

    now_str = datetime.now().strftime("%H:%M:%S")
    with state_lock:
        state["frame_id"] += 1
        state["last_rx_time"] = time.time()
        state["device_id"] = info["device_id"]
        state["esp_timestamp"] = info["esp_timestamp"]
        state["format_name"] = info["format_name"]
        state["resolution"] = info["resolution"]
        state["jpg_bytes_len"] = len(jpg_bytes)
        state["json_bytes_len"] = len(raw)
        state["updated_at"] = now_str
        state["jpeg_bytes"] = jpg_bytes
        fid = state["frame_id"]

    print(f"[IMAGE #{fid}] {info['device_id']} | {info['resolution']} | JPEG: {len(jpg_bytes)} B -> Web")


mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="web_viewer_01")
mqtt_client.on_connect = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message = on_message
mqtt_client.connect_async(BROKER_HOST, BROKER_PORT, 60)
mqtt_client.loop_start()


# ==========================================
# ROUTES WEB SERVER (FLASK)
# ==========================================
@app.route("/")
def index():
    return render_template("dashboard.html")


@app.route("/api/state")
def get_state():
    with state_lock:
        rx_age = time.time() - state["last_rx_time"] if state["last_rx_time"] > 0 else 999
        return jsonify({
            "broker_connected": state["broker_connected"],
            "esp32_online": rx_age <= 12.0,
            "frame_id": state["frame_id"],
            "device_id": state["device_id"],
            "esp_timestamp": state["esp_timestamp"],
            "format_name": state["format_name"],
            "resolution": state["resolution"],
            "jpg_bytes_len": state["jpg_bytes_len"],
            "json_bytes_len": state["json_bytes_len"],
            "updated_at": state["updated_at"],
        })


@app.route("/api/frame")
def get_frame():
    with state_lock:
        jpg = state["jpeg_bytes"]
    if jpg is None:
        return ("No frame yet", 404)
    return Response(
        jpg,
        mimetype="image/jpeg",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


@app.route("/api/save", methods=["POST"])
def save_current_frame():
    with state_lock:
        jpg = state["jpeg_bytes"]
        fid = state["frame_id"]
        dev = state["device_id"]
    if jpg is None:
        return jsonify({"error": "Chưa có ảnh để lưu"}), 400

    filename = datetime.now().strftime(f"{dev}_f{fid}_%Y%m%d_%H%M%S.jpg")
    filepath = os.path.join(SAVE_DIR, filename)
    with open(filepath, "wb") as f:
        f.write(jpg)
    return jsonify({"ok": True, "path": filepath})


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)