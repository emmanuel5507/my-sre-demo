"""Bounded open-loop checkout workload; reports dropped work instead of hiding overload."""
import argparse
import concurrent.futures
import json
import math
import random
import threading
import time
import urllib.error
import urllib.request
from collections import Counter

p = argparse.ArgumentParser()
p.add_argument('--url', default='http://127.0.0.1:8080')
p.add_argument('--rps', type=float, default=2)
p.add_argument('--seconds', type=int, default=300)
p.add_argument('--workers', type=int, default=32)
a = p.parse_args()
if not 0 < a.rps <= 100 or not 1 <= a.workers <= 128 or a.seconds <= 0:
    p.error('Use 0 < rps <= 100, 1 <= workers <= 128 and seconds > 0')
slots = threading.BoundedSemaphore(a.workers)
lock = threading.Lock()
results, latencies = Counter(), []

def visit():
    start = time.perf_counter()
    status = 'transport_error'
    try:
        req = urllib.request.Request(a.url.rstrip('/') + '/checkout',
              data=json.dumps({'user_id':random.randint(1,3)}).encode(),
              headers={'Content-Type':'application/json'}, method='POST')
        with urllib.request.urlopen(req, timeout=25) as r:
            status = str(r.status)
            r.read()
    except urllib.error.HTTPError as e:
        status = str(e.code)
        e.close()
    except (urllib.error.URLError, TimeoutError):
        pass
    finally:
        with lock:
            results[status] += 1
            latencies.append((time.perf_counter()-start)*1000)
        slots.release()

start = time.perf_counter()
scheduled = 0
with concurrent.futures.ThreadPoolExecutor(max_workers=a.workers) as pool:
    while time.perf_counter()-start < a.seconds:
        if slots.acquire(blocking=False):
            pool.submit(visit)
        else:
            results['generator_dropped'] += 1
        scheduled += 1
        time.sleep(max(0, start + scheduled/a.rps - time.perf_counter()))
latencies.sort()
percentile = lambda q: round(latencies[min(len(latencies)-1, math.ceil(q*len(latencies))-1)],1) if latencies else None
print(json.dumps({'target_rps':a.rps,'scheduled':scheduled,'results':dict(results),
                  'p50_ms':percentile(.5),'p95_ms':percentile(.95),'p99_ms':percentile(.99)},indent=2))
