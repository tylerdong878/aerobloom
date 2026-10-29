
from flask import Flask, request, jsonify, send_file
from pathlib import Path
from datetime import datetime, timezone
import sqlite3
import json

app = Flask(__name__)

DB_PATH = Path(__file__).with_name("readings.db")
app.config["MAX_CONTENT_LENGTH"] = 8192

# Initialize SQLite database
def initialize_database():
    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            CREATE TABLE IF NOT EXISTS readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                device_id TEXT NOT NULL,
                received_at TEXT NOT NULL,
                sensor_data TEXT NOT NULL
            )
        """)

# Health check
@app.get("/health")
def health():
    return jsonify({"status": "ok"})

# Receive data from ESP32
@app.post("/api/readings")
def receive_reading():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid JSON"}), 400

    required = [
        "device_id",
        "light_445nm",
        "air_temperature_c",
        "air_humidity_percent"
    ]

    if any(key not in data for key in required):
        return jsonify({"error": "Missing fields"}), 400

    timestamp = datetime.now(timezone.utc).isoformat()

    with sqlite3.connect(DB_PATH) as db:
        db.execute("""
            INSERT INTO readings
            (device_id, received_at, sensor_data)
            VALUES (?, ?, ?)
        """, (
            str(data["device_id"]),
            timestamp,
            json.dumps(data)
        ))

    print("Sensor data saved:", timestamp, flush=True)

    return jsonify({"status": "saved"}), 201

# Retrieve latest reading
@app.get("/api/readings/latest")
def get_latest_reading():
    with sqlite3.connect(DB_PATH) as db:
        row = db.execute("""
            SELECT received_at, sensor_data
            FROM readings
            ORDER BY id DESC
            LIMIT 1
        """).fetchone()

    if row is None:
        return jsonify({"status": "no data"})

    return jsonify({
        "received_at": row[0],
        "measurements": json.loads(row[1])
    })

@app.get("/")
def dashboard():
    return send_file(
        Path(__file__).with_name("dashboard.html")
    )

if __name__ == "__main__":
    initialize_database()

    print("Starting Aerobloom database server...")

    app.run(
    host="0.0.0.0",
    port=5055,
    debug=False
)
