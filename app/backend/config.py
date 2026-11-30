"""Settings, from the environment or app/backend/.env (see .env.example).

The defaults point at the local Supabase stack that `supabase start` runs in app/.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

_ = load_dotenv(Path(__file__).parent / ".env")

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://postgres:postgres@127.0.0.1:54322/postgres"
)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "http://127.0.0.1:54321").rstrip("/")
# Lets the backend upload and sign photos. Locally: SECRET_KEY from `supabase status -o env`.
SUPABASE_SECRET_KEY = os.environ.get("SUPABASE_SECRET_KEY", "")
# Where browsers reach Supabase, for the signed photo URLs the API hands out. The default is
# the frontend's proxy (app/frontend/next.config.ts), which also works from a phone.
SUPABASE_PUBLIC_URL = os.environ.get("SUPABASE_PUBLIC_URL", "/supabase").rstrip("/")
# Demos only: accept a photo with no plant in it when the bed's fruit is in it, such as a
# tomato prop on a box of soil, and count that fruit anywhere in the photo. Off unless "1".
DEMO_PROPS = os.environ.get("AEROBLOOM_DEMO_PROPS") == "1"
