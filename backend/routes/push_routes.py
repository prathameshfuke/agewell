"""Push subscriptions, the every-minute reminder tick, and the SOS button."""
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify, request

from auth import is_self
from services import push
from services.emergency_alert_service import get_family_contacts, send_emergency_sms
from services.settings_service import get_supabase_client

bp = Blueprint('push', __name__, url_prefix='/api')


@bp.route('/push/key', methods=['GET'])
def public_key():
    return jsonify({'public_key': push.PUBLIC_KEY, 'enabled': push.configured()})


@bp.route('/push/subscribe', methods=['POST'])
def subscribe():
    if not push.configured():
        return jsonify({'error': 'Reminders are not set up on the server yet.'}), 503
    try:
        push.save_subscription(g.user_id, (request.get_json(silent=True) or {}).get('subscription'))
    except ValueError as exc:
        return jsonify({'error': str(exc)}), 400
    return jsonify({'success': True})


@bp.route('/cron/reminders', methods=['POST'])
def reminders_tick():
    """Called every minute by Supabase pg_cron (auth.py checks X-Cron-Secret instead of a user token)."""
    rows = get_supabase_client().rpc('reminder_tick', {}).execute().data or []
    sent = 0
    for row in rows:
        name, at = row['medication_name'], row['dose_time']
        if row['kind'] == 'due':
            sent += push.send(row['recipients'], f'Time for {name}', f'Your {at} dose. Open AgeWell and tap "Take now" once you have had it.',
                              url='/elder/meds', tag=f"dose-{row['log_id']}")
        else:
            sent += push.send(row['recipients'], f'Missed dose: {name}', f'The {at} dose was not marked as taken.',
                              url='/', tag=f"missed-{row['log_id']}")
    low = get_supabase_client().rpc('refill_tick', {}).execute().data or []
    for row in low:
        n = row['pills_remaining']
        sent += push.send(row['recipients'], f"Refill {row['medication_name']} soon",
                          f"Only {n} {'pill' if n == 1 else 'pills'} left, less than 3 days of doses.",
                          url='/elder/meds', tag=f"refill-{row['medication_id']}")
    return jsonify({'events': len(rows) + len(low), 'pushed': sent})


def _e164(phone):
    """Indian 10-digit numbers get +91; anything else must already be in +<country> form."""
    digits = re.sub(r'[^\d+]', '', str(phone or ''))
    if re.fullmatch(r'[6-9]\d{9}', digits):
        return '+91' + digits
    if re.fullmatch(r'0[6-9]\d{9}', digits):
        return '+91' + digits[1:]
    return digits if re.fullmatch(r'\+\d{8,15}', digits) else ''


@bp.route('/sos', methods=['POST'])
def sos():
    """Elder pressed the emergency button: in-app alert, push to the care team, SMS to caregivers and the
    emergency contact. Reports what actually went out, so the screen never claims more than happened."""
    user_id = str((request.get_json(silent=True) or {}).get('user_id') or '').lower()
    if not user_id or not is_self(user_id):
        return jsonify({'error': 'Only the elder can send their own emergency alert.'}), 403

    client = get_supabase_client()
    rows = client.table('profiles').select('full_name, emergency_contact_name, emergency_contact_phone') \
        .eq('id', user_id).limit(1).execute().data or [{}]
    profile = rows[0]
    name = ' '.join(str(profile.get('full_name') or 'Your family member').split())[:80]

    try:  # the push and SMS below matter more than the in-app row: never let a DB hiccup stop them
        client.table('alerts').insert({
            'user_id': user_id, 'alert_type': 'health', 'severity': 'critical',
            'title': 'Emergency: needs help now', 'message': f'{name} pressed the emergency button.',
        }).execute()
    except Exception:
        pass

    caregivers = get_family_contacts(user_id)
    pushed = push.send([c['id'] for c in caregivers], f'Emergency: {name} needs help',
                       f'{name} pressed the emergency button. Call them now.', url='/family/dashboard', tag='sos')

    reason = 'They pressed the emergency button in AgeWell.'
    numbers = {}
    for c in caregivers:
        if _e164(c.get('phone')):
            numbers[_e164(c['phone'])] = c
    contact = _e164(profile.get('emergency_contact_phone'))
    if contact:
        numbers.setdefault(contact, {'id': 'emergency_contact', 'phone': contact})
    texted = sum(send_emergency_sms({**c, 'phone': phone}, name, reason) for phone, c in numbers.items())

    return jsonify({'success': True, 'caregivers': len(caregivers), 'pushed': pushed, 'texted': texted})


@bp.route('/checkin', methods=['POST'])
def checkin():
    """Elder tapped "I'm okay"."""
    user_id = str((request.get_json(silent=True) or {}).get('user_id') or '').lower()
    if not user_id or not is_self(user_id):
        return jsonify({'error': 'Only the elder can check in for themselves.'}), 403
    get_supabase_client().table('profiles').update(
        {'last_checkin_at': datetime.now(timezone.utc).isoformat()}).eq('id', user_id).execute()
    return jsonify({'success': True})


def _tz(row):
    try:
        return ZoneInfo(row.get('timezone') or 'Asia/Kolkata')
    except Exception:
        return ZoneInfo('Asia/Kolkata')


def is_overdue(row, now):
    """True when the elder's check-in time (their local clock) has passed today with no check-in, and we
    have not already alerted today. Bad timezone falls back to India time, like the reminder SQL."""
    if not row.get('checkin_time'):
        return False
    tz = _tz(row)
    local = now.astimezone(tz)
    if str(local.date()) == row.get('checkin_alerted_on') or local.strftime('%H:%M') < str(row['checkin_time'])[:5]:
        return False
    last = row.get('last_checkin_at')
    return not last or datetime.fromisoformat(last.replace('Z', '+00:00')).astimezone(tz).date() < local.date()


@bp.route('/cron/checkin-sweep', methods=['POST'])
def checkin_sweep():
    """Called every 15 min by pg_cron (X-Cron-Secret). Alerts caregivers of elders who have not checked in."""
    client, now = get_supabase_client(), datetime.now(timezone.utc)
    rows = client.table('profiles').select('id, full_name, timezone, checkin_time, last_checkin_at, checkin_alerted_on') \
        .not_.is_('checkin_time', 'null').execute().data or []
    alerted = 0
    for row in rows:
        if not is_overdue(row, now):
            continue
        name = ' '.join(str(row.get('full_name') or 'Your family member').split())[:80]
        caregivers = get_family_contacts(row['id'])
        push.send([c['id'] for c in caregivers], f'No check-in from {name}',
                  f'{name} has not tapped "I\'m okay" today. Please call them.', url='/family/dashboard', tag=f"checkin-{row['id']}")
        for c in caregivers:
            if _e164(c.get('phone')):
                send_emergency_sms({**c, 'phone': _e164(c['phone'])}, name, 'They have not checked in today.')
        local_day = str(now.astimezone(_tz(row)).date())
        client.table('profiles').update({'checkin_alerted_on': local_day}).eq('id', row['id']).execute()
        alerted += 1
    return jsonify({'checked': len(rows), 'alerted': alerted})
