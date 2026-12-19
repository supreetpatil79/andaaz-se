"""Media storage in Amazon S3 (optional).

The instance disk is the processing workspace: ffmpeg and the models read local files. When
ANDAAZ_BUCKET is set, a finished job's video and frames are copied to a private bucket and the
browser fetches them through short-lived signed links. Without it, media is served from disk.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import boto3

log = logging.getLogger(__name__)

BUCKET = os.environ.get("ANDAAZ_BUCKET", "")
REGION = os.environ.get("S3_REGION", "us-east-1")
URL_TTL_S = 3600


def enabled() -> bool:
    return bool(BUCKET)


def _client():
    return boto3.client("s3", region_name=REGION)


def key(job_id: str, rel: str) -> str:
    return f"jobs/{job_id}/{rel}"


def upload_job(job_id: str, job_dir: Path) -> list[str]:
    """Copy the video and every frame to S3. Returns the relative paths stored."""
    files = [("input.mp4", "video/mp4")]
    files += [(f"frames/{p.name}", "image/jpeg") for p in sorted((job_dir / "frames").glob("f*.jpg"))]
    s3, stored = _client(), []
    for rel, ctype in files:
        path = job_dir / rel
        if path.exists():
            s3.upload_file(str(path), BUCKET, key(job_id, rel),
                           ExtraArgs={"ContentType": ctype, "ServerSideEncryption": "AES256"})
            stored.append(rel)
    return stored


def signed_url(job_id: str, rel: str) -> str:
    return _client().generate_presigned_url(
        "get_object", Params={"Bucket": BUCKET, "Key": key(job_id, rel)}, ExpiresIn=URL_TTL_S)


def delete_job(job_id: str) -> None:
    s3 = _client()
    pages = s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=key(job_id, ""))
    for page in pages:
        objs = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if objs:
            s3.delete_objects(Bucket=BUCKET, Delete={"Objects": objs, "Quiet": True})
