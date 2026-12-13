import json
import urllib.error
import urllib.request
base = 'http://127.0.0.1:8080'
for route in ('/healthz','/readyz','/'):
    with urllib.request.urlopen(base+route, timeout=10) as r:
        assert r.status == 200, route
for user in (1,2,3):
    req = urllib.request.Request(base+'/checkout',data=json.dumps({'user_id':user}).encode(),headers={'Content-Type':'application/json'})
    with urllib.request.urlopen(req,timeout=25) as r:
        body = json.load(r)
        assert r.status == 201 and body['status'] == 'authorized' and body['order_id'], body
try:
    urllib.request.urlopen(urllib.request.Request(base+'/checkout',data=b'{"user_id":99}',headers={'Content-Type':'application/json'}),timeout=10)
    raise AssertionError('Expected 400')
except urllib.error.HTTPError as e:
    assert e.code == 400
print('PASS: health, readiness, page, three persisted checkout paths, input validation')
