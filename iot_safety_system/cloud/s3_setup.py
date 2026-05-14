import boto3
import logging
import os

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Config for Floci
FLOCI_ENDPOINT = os.environ.get("FLOCI_ENDPOINT", "http://localhost:4566")
BUCKET_NAME = "iot-models"

def setup_bucket():
    logger.info(f"Connecting to Floci at {FLOCI_ENDPOINT}...")
    try:
        s3 = boto3.client(
            's3',
            endpoint_url=FLOCI_ENDPOINT,
            aws_access_key_id='test',     # Dummy credentials for Floci
            aws_secret_access_key='test',
            region_name='us-east-1'
        )
        
        # Check if bucket exists
        response = s3.list_buckets()
        buckets = [bucket['Name'] for bucket in response.get('Buckets', [])]
        
        if BUCKET_NAME in buckets:
            logger.info(f"Bucket '{BUCKET_NAME}' already exists.")
        else:
            logger.info(f"Creating bucket '{BUCKET_NAME}'...")
            s3.create_bucket(Bucket=BUCKET_NAME)
            logger.info(f"Bucket '{BUCKET_NAME}' created successfully.")
            
    except Exception as e:
        logger.error(f"Failed to setup S3 bucket: {e}")

if __name__ == "__main__":
    setup_bucket()
