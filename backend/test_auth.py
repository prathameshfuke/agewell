"""Run: python test_auth.py  (no network: Supabase lookups are stubbed)."""
import auth
from app import app

ME, ELDER, STRANGER = (f'{c * 8}-0000-0000-0000-{c * 12}' for c in 'abc')
auth.SUPABASE_URL, auth.SERVICE_KEY = 'https://x.supabase.co', 'k'
auth.user_from_token = lambda t: ME if t == 'good' else None
auth.can_access = lambda caller, target: caller == target or target == ELDER
SESSIONS = {'s' * 0 + '11111111-1111-1111-1111-111111111111': ME, '22222222-2222-2222-2222-222222222222': STRANGER}
auth.session_patient = SESSIONS.get
from routes import linking_routes as lr
auth.db_rate_limit = lr.db_rate_limit = lambda *a, **k: None   # shared limiter unreachable -> in-process fallback


def call(path, token=None, method='get', **kw):
    headers = {'Authorization': f'Bearer {token}'} if token else {}
    return getattr(app.test_client(), method)(path, headers=headers, **kw).status_code


assert call('/health') == 200                                        # public
assert call('/api/diagnosis/history/' + ME) == 401                   # no token
assert call('/api/diagnosis/history/' + ME, 'bad') == 401            # bad token
assert call('/api/diagnosis/history/' + ME, 'good') != 401           # own data
assert call('/api/diagnosis/history/' + ELDER, 'good') != 403        # linked elder
assert call('/api/diagnosis/history/' + STRANGER, 'good') == 403     # someone else's
assert call('/api/link/my-elders/' + STRANGER, 'good') == 403        # caregiver_id must be self
assert call('/api/diagnosis/start', 'good', 'post', json={'patient_id': STRANGER, 'raw_complaint': 'x'}) == 403
assert call('/api/diagnosis/export-pdf/11111111-1111-1111-1111-111111111111', 'good') != 403   # own session
assert call('/api/diagnosis/export-pdf/22222222-2222-2222-2222-222222222222', 'good') == 403   # someone else's session
assert call('/api/diagnosis/audit/33333333-3333-3333-3333-333333333333', 'good') == 403        # unknown session fails closed
import os
os.environ['REQUIRE_AUTH'] = '0'; os.environ.pop('FLASK_DEBUG', None)
assert call('/api/diagnosis/history/' + ME) == 401                   # REQUIRE_AUTH=0 alone does not open the API

# CORS: only the real origins get the allow header
def cors(origin):
    return app.test_client().options('/health', headers={'Origin': origin, 'Access-Control-Request-Method': 'GET'}).headers.get('Access-Control-Allow-Origin')
assert cors('https://agewell-pi.vercel.app') == 'https://agewell-pi.vercel.app'
assert cors('http://localhost:5173') == 'http://localhost:5173'
assert cors('https://evil.example') is None

# Link-code join: the 11th wrong guess in the window is refused before any lookup
lr._join_failures.clear()
assert not lr.join_blocked(ME)
for _ in range(lr.JOIN_MAX_FAILURES):
    lr.record_join_failure(ME)
assert lr.join_blocked(ME) and not lr.join_blocked(STRANGER)
assert call('/api/link/join', 'good', 'post', json={'caregiver_id': ME, 'link_code': 'ABCDEF'}) == 429

# Ids must be plain UUID strings: routes strip() them, so padding or a non-string must not skip the check
assert call('/api/link/generate-code', 'good', 'post', json={'elder_id': ' ' + STRANGER}) == 400
assert call('/api/link/generate-code', 'good', 'post', json={'elder_id': [STRANGER]}) == 400
assert call('/api/diagnosis/history/' + STRANGER + '%0A', 'good') == 400   # trailing newline
assert call('/api/link/generate-code', 'good', 'post', json={'elder_id': ELDER}) == 403  # caregiver cannot mint a code for the elder
assert call('/api/link/generate-code', 'good', 'post', json={'elder_id': STRANGER}) == 403
# session_id sent as a multipart form field is checked too (upload-image)
assert call('/api/diagnosis/upload-image', 'good', 'post', data={'session_id': '22222222-2222-2222-2222-222222222222'}) == 403
assert call('/api/prescriptions/upload', 'good', 'post', data={'user_id': STRANGER}) == 403

# Oversized JSON is refused before parsing
big = {'Authorization': 'Bearer good', 'Content-Type': 'application/json'}
assert app.test_client().post('/api/diagnosis/start', data='{"a":"' + 'x' * 70000 + '"}', headers=big).status_code == 413

# Rate limit: the 6th share in the window is a 429 with a message and Retry-After
auth._calls.clear()
share = {'session_id': '11111111-1111-1111-1111-111111111111'}
assert all(call('/api/diagnosis/share', 'good', 'post', json=share) != 429 for _ in range(5))
r = app.test_client().post('/api/diagnosis/share', json=share, headers={'Authorization': 'Bearer good'})
assert r.status_code == 429 and 'Retry-After' in r.headers and 'too often' in r.json['error']

# Security headers; API responses are never cached
r = app.test_client().get('/api/diagnosis/history/' + ME, headers={'Authorization': 'Bearer good'})
assert r.headers['Cache-Control'] == 'no-store' and r.headers['X-Content-Type-Options'] == 'nosniff' and r.headers['X-Frame-Options'] == 'DENY'

# Uploads are judged by content, not name
import io
from PIL import Image
from werkzeug.datastructures import FileStorage
from services.uploads import read_image
def upload(data, fmt=None):
    return FileStorage(io.BytesIO(data), filename='x.png')
def img(fmt):
    b = io.BytesIO(); Image.new('RGB', (8, 8)).save(b, fmt); return b.getvalue()
assert read_image(upload(img('PNG')))[0].size == (8, 8)
assert read_image(upload(img('JPEG')))[0].size == (8, 8)
for bad in (img('GIF'), b'<script>alert(1)</script>', b'', b'%PDF-1.4 ' + b'0' * 100, img('PNG')[:40]):
    try:
        read_image(upload(bad)); raise SystemExit('accepted a bad upload')
    except ValueError:
        pass
try:
    read_image(upload(b'\x89PNG' + b'0' * (9 * 1024 * 1024))); raise SystemExit('accepted an oversized upload')
except ValueError as exc:
    assert 'too large' in str(exc)

# Legacy SQLite routes are gone
assert call('/api/users/1', 'good') == 404


# Shared limiter: when the DB says wait, the route is a 429 with that Retry-After
auth.db_rate_limit = lambda *a, **k: 42
r = app.test_client().post('/api/diagnosis/share', json=share, headers={'Authorization': 'Bearer good'})
assert r.status_code == 429 and r.headers['Retry-After'] == '42'
auth.db_rate_limit = lambda *a, **k: None

# Revoke: a link id is required, and someone else's link looks the same as a missing one
assert call('/api/link/revoke', 'good', 'post', json={}) == 400
assert call('/api/link/revoke', 'good', 'post', json={'link_id': 'nope'}) == 400
class _Q:
    def __init__(self, rows): self.rows, self.updates = rows, []
    def table(self, _): return self
    def select(self, *_): return self
    def eq(self, *_): return self
    def limit(self, *_): return self
    def update(self, v): self.updates.append(v); return self
    def execute(self): return type('R', (), {'data': self.rows})()
link = '44444444-4444-4444-4444-444444444444'
q = _Q([{'id': link, 'elder_id': STRANGER, 'caregiver_id': ELDER, 'status': 'active'}])
lr.get_supabase_client = lambda: q
assert call('/api/link/revoke', 'good', 'post', json={'link_id': link}) == 404 and not q.updates   # not a party
q = _Q([{'id': link, 'elder_id': ELDER, 'caregiver_id': ME, 'status': 'active'}])
lr.get_supabase_client = lambda: q
assert call('/api/link/revoke', 'good', 'post', json={'link_id': link}) == 200 and q.updates == [{'status': 'revoked'}]  # caregiver leaves

# Cron tick: only with the shared secret (no user token involved)
import os as _o
from routes import push_routes as pr
class _RPC:
    def __init__(self, rows, refill=False): self.rows, self.refill = rows, refill
    def rpc(self, name, *_a): self.name = name; return self
    def execute(self): return type('R', (), {'data': self.rows if (self.name == 'refill_tick') == self.refill else []})()
sent = []
pr.get_supabase_client = lambda: _RPC([{'kind': 'missed', 'log_id': 'x', 'elder_id': ELDER, 'medication_name': 'Metformin', 'dose_time': '08:00', 'recipients': [ELDER, ME]}])
pr.push.send = lambda ids, title, body, **k: sent.append((ids, title)) or len(ids)
_o.environ['CRON_SECRET'] = 's' * 40
tc = app.test_client()
assert tc.post('/api/cron/reminders').status_code == 401
assert tc.post('/api/cron/reminders', headers={'X-Cron-Secret': 'wrong'}).status_code == 401
assert tc.post('/api/cron/reminders', headers={'Authorization': 'Bearer good'}).status_code == 401   # a user token is not enough
r = tc.post('/api/cron/reminders', headers={'X-Cron-Secret': 's' * 40})
assert r.status_code == 200 and r.json == {'events': 1, 'pushed': 2} and sent == [([ELDER, ME], 'Missed dose: Metformin')]
sent.clear()
pr.get_supabase_client = lambda: _RPC([{'medication_id': 'm', 'elder_id': ELDER, 'medication_name': 'Metformin', 'pills_remaining': 4, 'recipients': [ELDER, ME]}], refill=True)
r = tc.post('/api/cron/reminders', headers={'X-Cron-Secret': 's' * 40})    # refill reminder reaches elder and caregiver
assert r.json['pushed'] == 2 and sent == [([ELDER, ME], 'Refill Metformin soon')], (r.json, sent)
_o.environ['CRON_SECRET'] = 'short'
assert tc.post('/api/cron/reminders', headers={'X-Cron-Secret': 'short'}).status_code == 401           # weak secret never accepted

# Daily digest: auth gate + counts for the day (stubbed tables)
from routes import digest_routes as dr
class _T:
    def __init__(self, rows): self.rows = rows
    def __getattr__(self, _n): return lambda *a, **k: self
    def execute(self): return type('R', (), {'data': self.rows})()
class _DB:
    DATA = {'profiles': [{'timezone': 'Asia/Kolkata'}], 'medications': [{'id': 'm1'}],
            'adherence_logs': [{'status': 'taken'}, {'status': 'taken'}, {'status': 'missed'}],
            'alerts': [{'title': 'Emergency', 'severity': 'critical'}, {'title': 'Low', 'severity': 'low'}],
            'diagnosis_sessions': [{'urgency_level': 'GO_NOW'}, {'urgency_level': 'ROUTINE'}],
            'wellness_checkins': [{'mood': 'good'}, {'mood': 'unwell'}]}
    def table(self, name): return _T(self.DATA[name])
d = dr.build_digest(_DB(), ELDER)
assert d['medicines'] == {'taken': 2, 'missed': 1, 'pending': 0}
assert d['alerts'] == {'count': 2, 'critical': 1, 'urgent_symptom_checks': 1, 'titles': ['Emergency', 'Low']}
assert d['checkins'] == {'count': 2, 'unwell': 1}
dr.get_supabase_client = lambda: _DB()
assert call('/api/digest/' + ELDER, 'good') == 200       # linked caregiver
assert call('/api/digest/' + STRANGER, 'good') == 403    # not linked
assert call('/api/digest/' + ME, 'good') == 403          # elder-side view of own id is not the caregiver digest
assert call('/api/digest/' + ELDER) == 401

# SOS: only for yourself; phone numbers normalised for SMS
assert call('/api/sos', 'good', 'post', json={'user_id': ELDER}) == 403
assert pr._e164('98765 43210') == '+919876543210' and pr._e164('09876543210') == '+919876543210'
assert pr._e164('+44 20 7946 0958') == '+442079460958' and pr._e164('12345') == '' and pr._e164(None) == ''

# Check-in sweep: overdue only after the elder's local check-in time, once per day, and not if checked in today
from datetime import datetime, timezone as _tz
_now = datetime(2026, 12, 9, 5, 0, tzinfo=_tz.utc)   # 10:30 in Asia/Kolkata
_row = {'checkin_time': '10:00:00', 'timezone': 'Asia/Kolkata', 'last_checkin_at': '2026-12-08T09:00:00+00:00'}
assert pr.is_overdue(_row, _now) and not pr.is_overdue({**_row, 'checkin_time': '11:00'}, _now)
assert not pr.is_overdue({**_row, 'last_checkin_at': '2026-12-09T04:40:00+00:00'}, _now)
assert not pr.is_overdue({**_row, 'checkin_alerted_on': '2026-12-09'}, _now) and not pr.is_overdue({**_row, 'checkin_time': None}, _now)
assert call('/api/cron/checkin-sweep', method='post') == 401         # cron path needs the secret

# Push subscriptions are validated
from services import push as _push
for bad in (None, {}, {'endpoint': 'http://x', 'keys': {'p256dh': 'a', 'auth': 'b'}}, {'endpoint': 'https://x', 'keys': {}}):
    try:
        _push.save_subscription(ME, bad); raise SystemExit('accepted a bad subscription')
    except ValueError:
        pass

# Service key aliases
import importlib, os as _os
_os.environ.pop('SUPABASE_SERVICE_KEY', None); _os.environ.pop('SUPABASE_SECRET_KEY', None); _os.environ['SUPABASE_SERVICE_ROLE_KEY'] = 'role'
assert importlib.reload(auth).SERVICE_KEY == 'role'
print('auth checks passed')
