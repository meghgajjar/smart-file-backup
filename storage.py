from pathlib import Path

from minio import Minio
from minio.error import S3Error


def upload_if_missing(
    client: Minio, bucket: str, key: str, source: Path
) -> bool:
    try:
        client.stat_object(bucket, key)
    except S3Error as error:
        if error.code != "NoSuchKey":
            raise

        client.fput_object(bucket, key, str(source))
        return True

    return False
def ensure_bucket(client: Minio, bucket: str) -> None:
    if client.bucket_exists(bucket):
        return

    try:
        client.make_bucket(bucket)
    except S3Error as error:
        if error.code != "BucketAlreadyOwnedByYou":
            raise
