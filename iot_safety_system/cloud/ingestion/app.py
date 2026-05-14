"""
ingestion/app.py — Cloud Ingestion API.
Nhan HTTP POST tu Pi (cloud_sender.py), ghi vao InfluxDB 1.8.
Grafana doc tu InfluxDB de ve bieu do.
"""
import logging
import os
from datetime import datetime

from flask import Flask, request, jsonify
from influxdb import InfluxDBClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)

INFLUX_HOST = os.environ.get("INFLUX_HOST", "influxdb")
INFLUX_PORT = int(os.environ.get("INFLUX_PORT", 8086))
INFLUX_USER = os.environ.get("INFLUX_USER", "admin")
INFLUX_PASS = os.environ.get("INFLUX_PASS", "admin123")
INFLUX_DB = os.environ.get("INFLUX_DB", "iot_sensors")


def _get_client():
    client = InfluxDBClient(
        host=INFLUX_HOST, port=INFLUX_PORT,
        username=INFLUX_USER, password=INFLUX_PASS,
        database=INFLUX_DB,
    )
    client.create_database(INFLUX_DB)
    return client


def _build_points(records):
    points = []
    for r in records:
        ts = r.get("timestamp")
        if ts is None:
            continue

        tags = {"device_id": r.get("device_id", "unknown")}
        fields = {}
        for field_name in ("temperature", "humidity", "co2_ppm", "light_raw", "risk_score"):
            val = r.get(field_name)
            if val is not None:
                try:
                    fields[field_name] = float(val)
                except (ValueError, TypeError):
                    pass

        if not fields:
            continue

        points.append({
            "measurement": "sensor_data",
            "tags": tags,
            "time": ts,
            "fields": fields,
        })
    return points


@app.route("/api/ingest", methods=["POST"])
def ingest():
    payload = request.get_json(silent=True)
    if not payload or "records" not in payload:
        return jsonify({"error": "invalid payload"}), 400

    records = payload.get("records", [])
    if not records:
        return jsonify({"status": "empty", "count": 0}), 200

    points = _build_points(records)
    if not points:
        return jsonify({"status": "no_valid_points"}), 200

    try:
        client = _get_client()
        client.write_points(points, time_precision="s")
        client.close()
        logger.info("Ingested %d points from %s", len(points), payload.get("device_id", "?"))
        return jsonify({"status": "ok", "ingested": len(points)}), 201
    except Exception as e:
        logger.error("InfluxDB write error: %s", e)
        return jsonify({"error": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "running"}), 200


if __name__ == "__main__":
    port = int(os.environ.get("INGESTION_PORT", 5000))
    logger.info("Ingestion API starting on port %d (InfluxDB=%s:%d)", port, INFLUX_HOST, INFLUX_PORT)
    app.run(host="0.0.0.0", port=port)
