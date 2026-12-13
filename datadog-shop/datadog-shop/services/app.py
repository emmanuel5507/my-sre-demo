"""Five independently deployed services sharing a small lab runtime."""
import json
import logging
import os
import random
import time
import uuid
from pathlib import Path

import psycopg
import requests
from ddtrace import tracer
from flask import Flask, g, jsonify, request, send_from_directory
from werkzeug.exceptions import HTTPException

SERVICE = os.getenv('DD_SERVICE', 'frontend')
ROLE = os.getenv('SERVICE_ROLE', SERVICE)
VERSION = os.getenv('DD_VERSION', '1.0.0')
ENV = os.getenv('DD_ENV', 'lab')
app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16384


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {'message': record.getMessage(), 'status': record.levelname.lower(),
                   'service': SERVICE, 'env': ENV, 'version': VERSION}
        # Let the tracer supply correctly formatted IDs (including 128-bit IDs).
        context = tracer.get_log_correlation_context()
        payload.update({'dd.trace_id': str(context.get('dd.trace_id', context.get('trace_id', '0'))),
                        'dd.span_id': str(context.get('dd.span_id', context.get('span_id', '0')))})
        if record.exc_info:
            payload['error.stack'] = self.formatException(record.exc_info)
        return json.dumps(payload)


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
log = logging.getLogger('shop.' + ROLE)
log.handlers = [handler]
log.setLevel(logging.INFO)
log.propagate = False


def faults():
    try:
        return json.loads(Path(os.getenv('FAULT_FILE', '/config/faults.json')).read_text()).get(ROLE, {})
    except (OSError, ValueError):
        return {}


def connect():
    password = Path(os.getenv('DB_PASSWORD_FILE', '/run/secrets/db_app_password')).read_text().strip()
    return psycopg.connect(host=os.getenv('DB_HOST', 'postgres'), dbname='shop', user='shop',
                          password=password, connect_timeout=2, options='-c statement_timeout=4000')


def call(service, path, payload=None):
    base = os.getenv(service.upper().replace('-', '_') + '_URL', f'http://{service}:8000')
    try:
        r = requests.request('POST' if payload is not None else 'GET', base + path,
                             json=payload, timeout=(1, 7))
    except requests.RequestException as exc:
        log.error('upstream_unavailable dependency=%s kind=%s', service, type(exc).__name__)
        raise UpstreamError(service, 503) from exc
    if r.status_code >= 400:
        log.error('upstream_failed dependency=%s status=%s', service, r.status_code)
        raise UpstreamError(service, 502)
    return r.json()


class UpstreamError(Exception):
    def __init__(self, service, status):
        self.service, self.status = service, status


@app.before_request
def begin():
    g.started = time.perf_counter()
    if request.path in ('/healthz', '/readyz', '/'):
        return
    f = faults()
    delay = min(max(float(f.get('delay_ms', 0)), 0), 3000)
    if delay:
        with tracer.trace('lab.delay', resource=ROLE):
            log.warning('fault_delay delay_ms=%s', delay)
            time.sleep(delay / 1000)
    cpu_ms = min(max(int(f.get('cpu_ms', 0)), 0), 2000)
    if cpu_ms:
        with tracer.trace('lab.cpu', resource=ROLE):
            until = time.perf_counter() + cpu_ms / 1000
            while time.perf_counter() < until:
                sum(i * i for i in range(1000))
    memory_mb = min(max(int(f.get('memory_mb', 0)), 0), 128)
    if memory_mb:
        g.memory_pressure = bytearray(memory_mb * 1024 * 1024)
        time.sleep(0.25)
    if random.random() < min(max(float(f.get('error_rate', 0)), 0), 1):
        raise RuntimeError('injected lab failure')


@app.after_request
def finish(response):
    if request.path not in ('/healthz', '/readyz'):
        span = tracer.current_root_span()
        if span:
            span.set_tag('lab.role', ROLE)
            if response.status_code >= 500:
                span.error = 1
        log.info('request_complete method=%s route=%s status=%s elapsed_ms=%.1f',
                 request.method, request.url_rule.rule if request.url_rule else 'unmatched',
                 response.status_code, (time.perf_counter() - g.started) * 1000)
    response.headers['X-Service-Version'] = VERSION
    return response


@app.errorhandler(UpstreamError)
def upstream_error(exc):
    return jsonify(error='dependency unavailable', dependency=exc.service), exc.status


@app.errorhandler(Exception)
def unexpected(exc):
    if isinstance(exc, HTTPException):
        return jsonify(error=exc.name), exc.code
    span = tracer.current_span()
    if span:
        span.set_exc_info(type(exc), exc, exc.__traceback__)
    log.exception('request_failed kind=%s', type(exc).__name__)
    return jsonify(error='internal failure', service=SERVICE), 500


@app.get('/healthz')
def health():
    return jsonify(status='ok', service=SERVICE, version=VERSION)


@app.get('/readyz')
def ready():
    if ROLE in ('user', 'order'):
        with connect() as conn:
            conn.execute('SELECT 1')
    return jsonify(status='ready')


def checkout_payload():
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return None
    user_id = data.get('user_id', 1)
    if type(user_id) is not int or not 1 <= user_id <= 3:
        return None
    return {'user_id': user_id, 'sku': 'coffee', 'quantity': 1}


if ROLE == 'frontend':
    @app.get('/')
    def index():
        return send_from_directory('static', 'index.html')

    @app.post('/checkout')
    def checkout():
        payload = checkout_payload()
        if payload is None:
            return jsonify(error='user_id must be 1, 2 or 3'), 400
        return jsonify(call('gateway', '/api/checkout', payload)), 201

elif ROLE == 'gateway':
    @app.post('/api/checkout')
    def gateway_checkout():
        payload = checkout_payload()
        if payload is None:
            return jsonify(error='invalid user'), 400
        user = call('user', f"/users/{payload['user_id']}")
        payload['user_id'] = user['id']
        return jsonify(call('order', '/orders', payload)), 201

elif ROLE == 'user':
    @app.get('/users/<int:user_id>')
    def user(user_id):
        with connect() as conn:
            db_delay = min(max(float(faults().get('db_delay_ms', 0)), 0), 3000)
            if db_delay:
                conn.execute('SELECT pg_sleep(%s)', (db_delay / 1000,))
            row = conn.execute('SELECT id, tier FROM users WHERE id = %s', (user_id,)).fetchone()
        return (jsonify(id=row[0], tier=row[1]) if row else (jsonify(error='not found'), 404))

elif ROLE == 'order':
    @app.post('/orders')
    def order():
        payload = checkout_payload()
        if payload is None:
            return jsonify(error='invalid user'), 400
        order_id = str(uuid.uuid4())
        # A deterministic mock authorization, never a real charge.
        payment = call('payment', '/payments', {'order_id': order_id, 'amount_cents': 1299})
        with connect() as conn:
            conn.execute('INSERT INTO orders (id, user_id, amount_cents, payment_status) VALUES (%s,%s,%s,%s)',
                         (order_id, payload['user_id'], 1299, payment['status']))
        log.info('order_created outcome=authorized')
        return jsonify(order_id=order_id, amount_cents=1299, status=payment['status'])

elif ROLE == 'payment':
    @app.post('/payments')
    def payment():
        with tracer.trace('payment.authorize', resource='mock-provider') as span:
            span.set_tag('payment.provider', 'mock')
            time.sleep(random.uniform(0.01, 0.04))
            log.info('payment_authorized provider=mock')
        return jsonify(status='authorized')
else:
    raise RuntimeError('Unknown SERVICE_ROLE')
