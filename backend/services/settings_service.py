import os
from typing import Optional

from supabase import Client, create_client

_supabase_client: Optional[Client] = None


def get_supabase_service_key() -> str:
    # Support both legacy and new Supabase naming.
    return (
        os.getenv('SUPABASE_SERVICE_KEY', '').strip()
        or os.getenv('SUPABASE_SECRET_KEY', '').strip()
        or os.getenv('SUPABASE_SERVICE_ROLE_KEY', '').strip()
    )


def get_supabase_client() -> Client:
    global _supabase_client

    if _supabase_client is not None:
        return _supabase_client

    url = os.getenv('SUPABASE_URL', '').strip()
    key = get_supabase_service_key()

    if not url or not key:
        raise RuntimeError('SUPABASE_URL and SUPABASE_SERVICE_KEY (or SUPABASE_SECRET_KEY) must be set.')

    _supabase_client = create_client(url, key)
    return _supabase_client
