"""Real localhost HTTP across five Flask apps; database mocked, no Agent/SaaS required.

Run separately from pytest: python tests/network_trace.py
This validates HTTP context propagation, not container or PostgreSQL deployment.
"""
import os
os.environ['DD_TRACE_ENABLED'] = 'true'
os.environ['DD_INSTRUMENTATION_TELEMETRY_ENABLED'] = 'false'
os.environ['DD_TRACE_SPAN_ATTRIBUTE_SCHEMA'] = 'v0'
os.environ['DD_TRACE_SAMPLE_RATE'] = '1.0'
os.environ['DD_TRACE_PROPAGATION_STYLE'] = 'datadog,tracecontext'
import importlib.util
import io
import json
import logging
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from ddtrace import patch, tracer
patch(flask=True, requests=True)
from werkzeug.serving import WSGIRequestHandler, make_server

spans=[]
class Capture:
    def process_trace(self, trace):
        spans.extend(trace)
        return None  # test-only sink; no network export
tracer.configure(trace_processors=[Capture()])

class FakeDB:
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def execute(self, query, params=None): return self
    def fetchone(self): return (1,'standard')

class Quiet(WSGIRequestHandler):
    def log_request(self, *args, **kwargs): pass

root=Path(__file__).resolve().parents[1]
servers=[]
buffers=[]
try:
    with tempfile.TemporaryDirectory() as directory:
        faults=Path(directory)/'faults.json'
        faults.write_text('{}')
        os.environ['FAULT_FILE']=str(faults)
        for role in ('frontend','gateway','user','order','payment'):
            os.environ['SERVICE_ROLE']=role
            os.environ['DD_SERVICE']=role
            spec=importlib.util.spec_from_file_location('http_'+role,root/'services/app.py')
            module=importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            module.connect=lambda:FakeDB()
            output=io.StringIO()
            handler=logging.StreamHandler(output)
            handler.setFormatter(module.JsonFormatter())
            module.log.handlers=[handler]
            buffers.append(output)
            server=make_server('127.0.0.1',0,module.app,threaded=True,request_handler=Quiet)
            servers.append(server)
            os.environ[role.upper()+'_URL']=f'http://127.0.0.1:{server.server_port}'
            threading.Thread(target=server.serve_forever,daemon=True).start()
        req=urllib.request.Request(os.environ['FRONTEND_URL']+'/checkout',data=b'{"user_id":1}',headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=15) as r:
            assert r.status==201 and json.load(r)['status']=='authorized'
        # Request teardown finishes after the response is sent.
        deadline=time.monotonic()+5
        while len([s for s in spans if s.name=='flask.request']) < 5 and time.monotonic()<deadline:
            time.sleep(.05)
        entries=[s for s in spans if s.name=='flask.request']
        assert len(entries)==5, [(s.name,s.resource) for s in spans]
        assert len({s.trace_id for s in entries})==1, 'Broken HTTP trace propagation'
        assert {'POST /checkout','POST /api/checkout','GET /users/<int:user_id>','POST /orders','POST /payments'}=={s.resource for s in entries}
        ids={s.span_id for s in spans}
        assert all(s.parent_id in ids for s in entries if s.resource!='POST /checkout')
        logs=[json.loads(line) for buf in buffers for line in buf.getvalue().splitlines()]
        assert {'frontend','gateway','user','order','payment'} <= {l['service'] for l in logs}
        trace_ids={l['dd.trace_id'] for l in logs}
        assert len(trace_ids)==1 and '0' not in trace_ids, trace_ids
        print('PASS: HTTP 201 across five real localhost servers; five Flask entry spans share one trace; parent links and nonzero correlated logs verified. Database mocked; no Agent export.')
finally:
    for server in servers:
        server.shutdown()
        server.server_close()
    tracer.shutdown()
