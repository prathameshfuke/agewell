"""Browser push (Web Push + VAPID). Keys: VAPID_PUBLIC_KEY / VAPID_PRIVATE_KEY, both base64url
(generate once: python -m services.push). Subscriptions live in public.push_subscriptions."""
import base64
import json
import os

from pywebpush import WebPushException, webpush

from services.settings_service import get_supabase_client

PUBLIC_KEY = os.getenv('VAPID_PUBLIC_KEY', '').strip()
PRIVATE_KEY = os.getenv('VAPID_PRIVATE_KEY', '').strip()
CONTACT = os.getenv('VAPID_CONTACT', 'mailto:alerts@agewell.app')


def configured():
    return bool(PUBLIC_KEY and PRIVATE_KEY)


def save_subscription(user_id, subscription):
    """Store a PushSubscription.toJSON() for user_id. Raises ValueError for a malformed one."""
    endpoint = str((subscription or {}).get('endpoint') or '')
    keys = (subscription or {}).get('keys') or {}
    p256dh, auth = str(keys.get('p256dh') or ''), str(keys.get('auth') or '')
    if not endpoint.startswith('https://') or len(endpoint) > 1000 or not p256dh or not auth \
            or len(p256dh) > 200 or len(auth) > 100:
        raise ValueError('Not a valid push subscription.')
    # A phone shared by two accounts keeps one subscription: the latest sign-in owns it.
    get_supabase_client().table('push_subscriptions').upsert(
        {'user_id': user_id, 'endpoint': endpoint, 'p256dh': p256dh, 'auth': auth},
        on_conflict='endpoint').execute()


def send(user_ids, title, body, url='/', tag=None):
    """Push to every device of these users. Returns how many devices accepted it. Never raises."""
    if not configured() or not user_ids:
        return 0
    client = get_supabase_client()
    try:
        rows = client.table('push_subscriptions').select('id, endpoint, p256dh, auth') \
            .in_('user_id', list(set(user_ids))).execute().data or []
    except Exception:
        return 0
    payload = json.dumps({'title': title, 'body': body, 'url': url, 'tag': tag})
    delivered = 0
    for row in rows:
        try:
            webpush({'endpoint': row['endpoint'], 'keys': {'p256dh': row['p256dh'], 'auth': row['auth']}},
                    payload, vapid_private_key=PRIVATE_KEY, vapid_claims={'sub': CONTACT}, ttl=3600, timeout=10)
            delivered += 1
        except WebPushException as exc:
            if exc.response is not None and exc.response.status_code in (404, 410):  # unsubscribed or expired
                client.table('push_subscriptions').delete().eq('id', row['id']).execute()
        except Exception:
            pass  # one bad device must not stop the rest
    return delivered


if __name__ == '__main__':
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    key = ec.generate_private_key(ec.SECP256R1())
    b64 = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b'=').decode()
    print('VAPID_PRIVATE_KEY=' + b64(key.private_numbers().private_value.to_bytes(32, 'big')))
    print('VAPID_PUBLIC_KEY=' + b64(key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)))
