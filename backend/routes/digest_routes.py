"""GET /api/digest/<elder_id>: one day's summary for a caregiver. auth.py already requires the caller to be
the elder or linked to them (elder_id is an ELDER_KEY); only the elder's own account is turned away here."""
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from flask import Blueprint, g, jsonify

from services.settings_service import get_supabase_client

bp = Blueprint('digest', __name__, url_prefix='/api/digest')


def build_digest(client, elder_id, now=None):
    rows = client.table('profiles').select('timezone').eq('id', elder_id).limit(1).execute().data or [{}]
    try:
        tz = ZoneInfo(rows[0].get('timezone') or 'UTC')
    except Exception:
        tz = timezone.utc
    local = (now or datetime.now(timezone.utc)).astimezone(tz)
    start = datetime.combine(local.date(), time.min, tzinfo=tz)
    lo, hi = start.isoformat(), (start + timedelta(days=1)).isoformat()

    def day(table, cols, col, **eq):
        q = client.table(table).select(cols)
        for k, v in eq.items():
            q = q.eq(k, v)
        return q.gte(col, lo).lt(col, hi).execute().data or []

    meds = [m['id'] for m in client.table('medications').select('id').eq('user_id', elder_id).execute().data or []]
    logs = []
    if meds:
        logs = client.table('adherence_logs').select('status').in_('medication_id', meds) \
            .gte('scheduled_time', lo).lt('scheduled_time', hi).execute().data or []
    count = lambda status: sum(1 for l in logs if l.get('status') == status)

    alerts = day('alerts', 'title, severity, created_at', 'created_at', user_id=elder_id)
    urgent = day('diagnosis_sessions', 'urgency_level, created_at', 'created_at', patient_id=elder_id)
    checkins = day('wellness_checkins', 'mood, created_at', 'created_at', user_id=elder_id)
    return {
        'date': local.date().isoformat(),
        'medicines': {'taken': count('taken'), 'missed': count('missed'), 'pending': count('pending')},
        'alerts': {'count': len(alerts), 'critical': sum(1 for a in alerts if a.get('severity') in ('high', 'critical')),
                   'urgent_symptom_checks': sum(1 for s in urgent if s.get('urgency_level') == 'GO_NOW'),
                   'titles': [a['title'] for a in alerts[:3]]},
        'checkins': {'count': len(checkins), 'unwell': sum(1 for c in checkins if c.get('mood') == 'unwell')},
    }


@bp.route('/<elder_id>', methods=['GET'])
def digest(elder_id):
    if g.get('user_id') == elder_id.strip().lower():
        return jsonify({'error': 'The daily digest is for caregivers.'}), 403
    return jsonify(build_digest(get_supabase_client(), elder_id.strip().lower()))
