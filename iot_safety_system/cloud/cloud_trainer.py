import boto3
import csv
import json
import logging
import os
import subprocess
import time
from datetime import datetime
from influxdb import InfluxDBClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# Configuration
INFLUX_HOST = os.environ.get("INFLUX_HOST", "192.168.50.137") # IP của Pi 3B+
INFLUX_PORT = int(os.environ.get("INFLUX_PORT", 8086))
INFLUX_USER = os.environ.get("INFLUX_USER", "admin")
INFLUX_PASS = os.environ.get("INFLUX_PASS", "admin123")
INFLUX_DB = os.environ.get("INFLUX_DB", "iot_sensors")

FLOCI_ENDPOINT = os.environ.get("FLOCI_ENDPOINT", "http://localhost:4566")
BUCKET_NAME = "iot-models"

CLOUD_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = os.path.abspath(os.path.join(CLOUD_DIR, ".."))
EXPORT_CSV_PATH = os.path.join(CLOUD_DIR, "data_export.csv")
MODELS_DIR = os.path.join(CLOUD_DIR, "models")

def export_data_from_influx():
    logger.info("Exporting data from InfluxDB to CSV...")
    client = InfluxDBClient(host=INFLUX_HOST, port=INFLUX_PORT, username=INFLUX_USER, password=INFLUX_PASS, database=INFLUX_DB)
    
    # Lấy dữ liệu 7 ngày gần nhất để train (hoặc có thể tăng lên)
    query = "SELECT temperature, humidity, co2_ppm, light_raw FROM sensor_data WHERE time > now() - 7d ORDER BY time ASC"
    
    try:
        result = client.query(query)
        points = list(result.get_points())
        
        if not points:
            logger.error("No data found in InfluxDB to train on.")
            return False
            
        with open(EXPORT_CSV_PATH, 'w', newline='') as csvfile:
            fieldnames = ['timestamp', 'temperature', 'humidity', 'co2_ppm', 'light_raw']
            writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
            writer.writeheader()
            
            for point in points:
                writer.writerow({
                    'timestamp': point['time'],
                    'temperature': point.get('temperature', 0.0),
                    'humidity': point.get('humidity', 0.0),
                    'co2_ppm': point.get('co2_ppm', 0.0),
                    'light_raw': point.get('light_raw', 0.0)
                })
                
        logger.info(f"Exported {len(points)} records to {EXPORT_CSV_PATH}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to export data from InfluxDB: {e}")
        return False

def train_and_export_model():
    logger.info("Starting model training process...")
    train_script = os.path.join(PROJECT_ROOT, "tools", "training", "train_lstm.py")
    export_script = os.path.join(PROJECT_ROOT, "tools", "training", "export_tflite.py")
    
    # 1. Train LSTM
    train_cmd = [
        "python", train_script,
        "--data", EXPORT_CSV_PATH,
        "--output", MODELS_DIR,
        "--epochs", "30" # Cập nhật tùy nhu cầu
    ]
    logger.info(f"Running command: {' '.join(train_cmd)}")
    result = subprocess.run(train_cmd, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        logger.error("Training failed.")
        return False
        
    # 2. Export to TFLite
    h5_path = os.path.join(MODELS_DIR, "model.h5")
    tflite_path = os.path.join(MODELS_DIR, "model.tflite")
    export_cmd = [
        "python", export_script,
        "--model", h5_path,
        "--output", tflite_path,
        "--quant", "dynamic"
    ]
    logger.info(f"Running command: {' '.join(export_cmd)}")
    result = subprocess.run(export_cmd, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        logger.error("Exporting TFLite model failed.")
        return False
        
    return True

def upload_to_floci_s3():
    logger.info("Uploading new model to Floci S3...")
    tflite_path = os.path.join(MODELS_DIR, "model.tflite")
    
    if not os.path.exists(tflite_path):
        logger.error(f"File {tflite_path} not found.")
        return False
        
    try:
        s3 = boto3.client(
            's3',
            endpoint_url=FLOCI_ENDPOINT,
            aws_access_key_id='test',
            aws_secret_access_key='test',
            region_name='us-east-1'
        )
        
        # Upload model
        s3.upload_file(tflite_path, BUCKET_NAME, 'model.tflite')
        logger.info(f"Uploaded model.tflite to bucket {BUCKET_NAME}")
        
        # Upload metadata
        meta_data = {
            "last_updated": datetime.now().isoformat(),
            "version": int(time.time()),
            "note": "Auto-retrained model due to concept drift"
        }
        meta_path = os.path.join(MODELS_DIR, "model_meta.json")
        with open(meta_path, 'w') as f:
            json.dump(meta_data, f)
            
        s3.upload_file(meta_path, BUCKET_NAME, 'model_meta.json')
        logger.info(f"Uploaded model_meta.json to bucket {BUCKET_NAME}")
        return True
        
    except Exception as e:
        logger.error(f"Failed to upload to Floci S3: {e}")
        return False

def trigger_retrain():
    if not export_data_from_influx():
        return
    if not train_and_export_model():
        return
    if not upload_to_floci_s3():
        return
    logger.info("Cloud retraining pipeline completed successfully.")

if __name__ == "__main__":
    trigger_retrain()
