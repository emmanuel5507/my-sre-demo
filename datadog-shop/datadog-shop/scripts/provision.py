"""Datadog REST provisioning. Default is monitor validation; --apply writes objects."""
import argparse
import getpass
import json
import os
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
p = argparse.ArgumentParser()
p.add_argument('--apply', action='store_true')
p.add_argument('--kubernetes', action='store_true')
p.add_argument('--catalog', action='store_true')
p.add_argument('--slo', action='store_true')
p.add_argument('--event', metavar='PAYMENT_VERSION', help='Post a payment deployment event only')
a = p.parse_args()
site = os.getenv('DD_SITE', 'datadoghq.com')
allowed = {'datadoghq.com','datadoghq.eu','us3.datadoghq.com','us5.datadoghq.com','ap1.datadoghq.com','ap2.datadoghq.com','uk1.datadoghq.com'}
if site not in allowed:
    raise SystemExit('Set DD_SITE to a supported Datadog site, not a URL')
api_key = (ROOT/'.secrets/dd_api_key').read_text().strip()
app_key = os.getenv('DD_APP_KEY') or getpass.getpass('Datadog application key (hidden, never saved): ').strip()
if not api_key or not app_key:
    raise SystemExit('Both API and application keys are required')
headers = {'DD-API-KEY':api_key,'DD-APPLICATION-KEY':app_key,'Content-Type':'application/json'}

def api(method, path, body=None):
    req = urllib.request.Request('https://api.'+site+path,
            data=json.dumps(body).encode() if body is not None else None, headers=headers,method=method)
    try:
        with urllib.request.urlopen(req,timeout=30) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:2000]
        raise SystemExit(f'Datadog {method} {path}: HTTP {exc.code}: {detail}') from None

def read(name):
    return json.loads((ROOT/'datadog'/name).read_text(encoding='utf-8'))

if a.event:
    if not a.apply:
        raise SystemExit('Use --apply --event VERSION to send the release event')
    event = api('POST','/api/v1/events',{'title':'Payment deployment '+a.event,'text':'Trace Coffee payment release '+a.event,
             'tags':['deployment','app:trace-coffee','env:lab','service:payment','version:'+a.event]})
    print('Created deployment event',event['event']['id'])
    raise SystemExit(0)

monitors = read('monitors.json') + (read('monitors-k8s.json') if a.kubernetes else [])
notify = os.getenv('DD_NOTIFY','')
for m in monitors:
    m['message'] = m['message'].replace('__NOTIFY__',notify)
    api('POST','/api/v1/monitor/validate',m)
print(f'Validated {len(monitors)} monitor definitions against Datadog.')
if not a.apply:
    print('No objects created. Dashboard JSON can also be imported in the Datadog UI. Use --apply to provision.')
    raise SystemExit(0)

state_path = ROOT / '.state' / (site+'.json')
state_path.parent.mkdir(exist_ok=True)
state = json.loads(state_path.read_text()) if state_path.exists() else {}
def save():
    state_path.write_text(json.dumps(state,indent=2), encoding='utf-8')

def upsert(key, endpoint, body):
    existing = state.get(key)
    result = api('PUT' if existing else 'POST', endpoint+('/'+str(existing) if existing else ''),body)
    # SLO creation wraps the object in data[].
    obj = result['data'][0] if 'data' in result and isinstance(result['data'],list) else result
    state[key] = obj['id']
    save()
    print('Provisioned',key,'id='+str(obj['id']))

upsert('dashboard','/api/v1/dashboard',read('dashboard.json'))
for monitor in monitors:
    upsert(monitor['name'],'/api/v1/monitor',monitor)
if a.slo:
    upsert('slo','/api/v1/slo',read('slo.json'))
if a.catalog:
    for definition in read('catalog.json'):
        api('POST','/api/v2/services/definitions',definition)
    print('Catalog service definitions upserted')
print('State saved locally. Reuse this state for updates. No notification destination is configured unless DD_NOTIFY is set.')
