import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

from fastapi import FastAPI, HTTPException, Query


# ==================================================
# 1. CONFIGURATION
# ==================================================

MQTT_HOST = "127.0.0.1"
MQTT_PORT = 1883

MQTT_TOPIC = "chat/message"

# Database nằm cùng thư mục với main.py
BASE_DIR = Path(__file__).resolve().parent
DATABASE_PATH = BASE_DIR / "messages.db"


# ==================================================
# 2. DATABASE
# ==================================================

def get_db_connection():
    return sqlite3.connect(
        DATABASE_PATH,
        timeout=10,
    )


def init_db():
    with get_db_connection() as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                topic TEXT NOT NULL,
                payload TEXT NOT NULL,
                received_at TEXT NOT NULL
            )
        """)

        db.commit()


def save_message(topic, payload):
    received_at = datetime.now(
        timezone.utc
    ).isoformat()

    with get_db_connection() as db:
        db.execute(
            """
            INSERT INTO messages (
                topic,
                payload,
                received_at
            )
            VALUES (?, ?, ?)
            """,
            (topic, payload, received_at),
        )

        db.commit()


# ==================================================
# 3. MQTT CALLBACKS
# ==================================================

def on_connect(
    client,
    userdata,
    flags,
    reason_code,
    properties,
):
    if reason_code.is_failure:
        print(
            f"[MQTT] Connection failed: {reason_code}"
        )
        return

    print("[MQTT] Connected to Broker")

    client.subscribe(MQTT_TOPIC)

    print(f"[MQTT] Subscribed to {MQTT_TOPIC}")


def on_message(client, userdata, message):
    try:
        payload = message.payload.decode("utf-8")

        save_message(
            message.topic,
            payload,
        )

        print(
            f"[DB] Saved message: {payload}"
        )

    except Exception as error:
        print(f"[ERROR] Cannot save message: {error}")


# ==================================================
# 4. FASTAPI LIFESPAN
# ==================================================

mqtt_client = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global mqtt_client

    # Khởi tạo database
    init_db()

    print("[DB] Database initialized")

    # Tạo MQTT Client
    mqtt_client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="fastapi_database_subscriber",
    )

    mqtt_client.on_connect = on_connect
    mqtt_client.on_message = on_message

    # Kết nối đến Broker Python của bạn
    mqtt_client.connect(
        MQTT_HOST,
        MQTT_PORT,
        keepalive=60,
    )

    # Chạy MQTT network loop ở thread nền
    mqtt_client.loop_start()

    print("[API] FastAPI started")

    yield

    # Dừng MQTT khi FastAPI tắt
    mqtt_client.disconnect()
    mqtt_client.loop_stop()

    print("[API] FastAPI stopped")


app = FastAPI(
    title="MQTT Database API",
    description="Receive MQTT messages and store them in SQLite",
    version="1.0.0",
    lifespan=lifespan,
)


# ==================================================
# 5. API ENDPOINTS
# ==================================================

@app.get("/")
def home():
    return {
        "message": "MQTT Database API is running"
    }


@app.get("/messages")
def get_messages(
    limit: int = Query(default=100, ge=1, le=1000),
):
    with get_db_connection() as db:
        db.row_factory = sqlite3.Row

        rows = db.execute(
            """
            SELECT id, topic, payload, received_at
            FROM messages
            ORDER BY id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()

    return [dict(row) for row in rows]


@app.get("/messages/latest")
def get_latest_message():
    with get_db_connection() as db:
        db.row_factory = sqlite3.Row

        row = db.execute(
            """
            SELECT id, topic, payload, received_at
            FROM messages
            ORDER BY id DESC
            LIMIT 1
            """
        ).fetchone()

    if row is None:
        raise HTTPException(
            status_code=404,
            detail="No messages found",
        )

    return dict(row)