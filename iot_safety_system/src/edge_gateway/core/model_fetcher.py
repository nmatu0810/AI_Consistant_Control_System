import boto3
import json
import logging
import os
import shutil

logger = logging.getLogger(__name__)

class ModelFetcher:
    """
    Fetches the latest model from Floci S3.
    Called periodically by APScheduler.
    """
    def __init__(self, endpoint_url: str, ai_engine):
        self.endpoint_url = endpoint_url
        self.ai_engine = ai_engine
        self.bucket_name = "iot-models"
        self.local_model_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models", "model_dynamic.tflite")
        self.local_meta_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models", "model_meta.json")
        self.tmp_model_path = "/tmp/model_new.tflite"

    def get_local_version(self):
        if os.path.exists(self.local_meta_path):
            try:
                with open(self.local_meta_path, 'r') as f:
                    meta = json.load(f)
                    return meta.get("version", 0)
            except Exception:
                return 0
        return 0

    def check_and_update(self):
        logger.info(f"Checking for model updates at {self.endpoint_url}...")
        try:
            s3 = boto3.client(
                's3',
                endpoint_url=self.endpoint_url,
                aws_access_key_id='test',
                aws_secret_access_key='test',
                region_name='us-east-1'
            )
            
            # Download meta
            try:
                meta_obj = s3.get_object(Bucket=self.bucket_name, Key='model_meta.json')
                remote_meta = json.loads(meta_obj['Body'].read().decode('utf-8'))
                remote_version = remote_meta.get("version", 0)
            except s3.exceptions.NoSuchKey:
                logger.info("No model_meta.json found on S3. Skipping update.")
                return
                
            local_version = self.get_local_version()
            
            if remote_version > local_version:
                logger.info(f"New model version found: {remote_version} > {local_version}. Downloading...")
                
                # Download model to tmp
                s3.download_file(self.bucket_name, 'model.tflite', self.tmp_model_path)
                
                # Attempt hot-reload
                if self.ai_engine.hot_reload(self.tmp_model_path):
                    logger.info("Hot-reload successful. Committing new model to disk.")
                    # Move tmp model to actual path
                    os.makedirs(os.path.dirname(self.local_model_path), exist_ok=True)
                    shutil.move(self.tmp_model_path, self.local_model_path)
                    
                    # Update local meta
                    with open(self.local_meta_path, 'w') as f:
                        json.dump(remote_meta, f)
                else:
                    logger.error("Hot-reload failed. Discarding downloaded model.")
            else:
                logger.debug(f"Local model is up to date (version {local_version}).")
                
        except Exception as e:
            logger.error(f"Error checking for model update: {e}")
