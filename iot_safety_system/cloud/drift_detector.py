import json
import logging
import os
import subprocess
from influxdb import InfluxDBClient

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)

# Configuration
INFLUX_HOST = os.environ.get("INFLUX_HOST", "192.168.1.100") # IP của Pi 3B+
INFLUX_PORT = int(os.environ.get("INFLUX_PORT", 8086))
INFLUX_USER = os.environ.get("INFLUX_USER", "admin")
INFLUX_PASS = os.environ.get("INFLUX_PASS", "admin123")
INFLUX_DB = os.environ.get("INFLUX_DB", "iot_sensors")

BASELINE_FILE = os.path.join(os.path.dirname(__file__), "baseline.json")

# Drift thresholds
DRIFT_THRESHOLD_CO2_PCT = 0.15  # 15% change in mean
DRIFT_THRESHOLD_TEMP_STD = 2.0  # 2.0 degree increase in std dev

def get_baseline():
    if os.path.exists(BASELINE_FILE):
        with open(BASELINE_FILE, 'r') as f:
            return json.load(f)
    return {"mean_co2": 400.0, "std_temp": 1.0}

def update_baseline(mean_co2, std_temp):
    with open(BASELINE_FILE, 'w') as f:
        json.dump({"mean_co2": mean_co2, "std_temp": std_temp}, f)
    logger.info("Updated baseline values.")

def check_drift(dry_run=False):
    logger.info(f"Connecting to InfluxDB at {INFLUX_HOST}:{INFLUX_PORT}...")
    client = InfluxDBClient(host=INFLUX_HOST, port=INFLUX_PORT, username=INFLUX_USER, password=INFLUX_PASS, database=INFLUX_DB)
    
    try:
        # Get stats for the last 24 hours
        query = "SELECT MEAN(co2_ppm) as mean_co2, STDDEV(temperature) as std_temp FROM sensor_data WHERE time > now() - 24h"
        result = client.query(query)
        points = list(result.get_points())
        
        if not points:
            logger.warning("No data found in the last 24 hours. Skipping drift check.")
            return

        current_stats = points[0]
        curr_mean_co2 = current_stats.get('mean_co2', 400.0)
        curr_std_temp = current_stats.get('std_temp', 1.0)
        
        if curr_mean_co2 is None: curr_mean_co2 = 400.0
        if curr_std_temp is None: curr_std_temp = 1.0
        
        logger.info(f"Current Stats - Mean CO2: {curr_mean_co2:.2f}, Std Temp: {curr_std_temp:.2f}")
        
        baseline = get_baseline()
        base_mean_co2 = baseline['mean_co2']
        base_std_temp = baseline['std_temp']
        
        logger.info(f"Baseline Stats - Mean CO2: {base_mean_co2:.2f}, Std Temp: {base_std_temp:.2f}")
        
        drift_co2 = abs(curr_mean_co2 - base_mean_co2) / max(base_mean_co2, 1.0)
        drift_temp = curr_std_temp - base_std_temp
        
        is_drifting = False
        if drift_co2 > DRIFT_THRESHOLD_CO2_PCT:
            logger.warning(f"Concept Drift detected in CO2! Change: {drift_co2*100:.2f}% > {DRIFT_THRESHOLD_CO2_PCT*100}%")
            is_drifting = True
            
        if drift_temp > DRIFT_THRESHOLD_TEMP_STD:
            logger.warning(f"Concept Drift detected in Temp! Std Increase: {drift_temp:.2f} > {DRIFT_THRESHOLD_TEMP_STD}")
            is_drifting = True
            
        if is_drifting:
            if not dry_run:
                logger.info("Triggering cloud trainer...")
                update_baseline(curr_mean_co2, curr_std_temp)
                trainer_path = os.path.join(os.path.dirname(__file__), "cloud_trainer.py")
                subprocess.Popen(["python", trainer_path])
            else:
                logger.info("[Dry Run] Would trigger retrain here.")
        else:
            logger.info("No significant drift detected. Model is healthy.")
            
    except Exception as e:
        logger.error(f"Error checking for drift: {e}")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true", help="Do not trigger trainer if drift is found")
    args = parser.parse_args()
    
    check_drift(dry_run=args.dry_run)
