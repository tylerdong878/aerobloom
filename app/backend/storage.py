"""Photos and videos in the private "media" Supabase Storage bucket.

Paths start with the garden's id, e.g. 3/beds/7/<uuid>.jpg (the database checks it); the
media table records them.
Browsers get short-lived signed URLs, never the bucket itself.
"""

from functools import cache

from fastapi import HTTPException
from supabase import Client, create_client

from config import SUPABASE_PUBLIC_URL, SUPABASE_SECRET_KEY, SUPABASE_URL

BUCKET = "media"
# Long enough for a dashboard left open; it refetches its data well within this.
SIGNED_FOR_S = 60 * 60


@cache
def _bucket():
    if not SUPABASE_SECRET_KEY:
        raise HTTPException(
            503,
            "The backend has no SUPABASE_SECRET_KEY, so it can't store photos. See app/backend/.env.example.",
        )
    client: Client = create_client(SUPABASE_URL, SUPABASE_SECRET_KEY)
    return client.storage.from_(BUCKET)


def upload(path: str, data: bytes, content_type: str):
    _ = _bucket().upload(path, data, {"content-type": content_type})


def remove(paths: list[str]):
    if paths:
        _ = _bucket().remove(paths)


def signed_urls(paths: list[str]) -> dict[str, str]:
    """A URL a browser can load for each path, by path. Files that don't exist are left out."""
    if not paths:
        return {}
    signed = _bucket().create_signed_urls(list(set(paths)), SIGNED_FOR_S)
    return {
        item["path"]: item["signedURL"].replace(SUPABASE_URL, SUPABASE_PUBLIC_URL, 1)
        for item in signed
        if item["path"] and item["signedURL"]
    }
