import argparse
import json
from pathlib import Path

PRESETS = {
    'reset': {},
    'slow-payment': {'payment': {'delay_ms': 1200}},
    'multi-slow': {'user': {'delay_ms': 500}, 'payment': {'delay_ms': 900}},
    'errors': {'payment': {'error_rate': 0.5}},
    'slow-db': {'user': {'db_delay_ms': 1500}},
    'cpu': {'payment': {'cpu_ms': 700}},
    'memory': {'payment': {'memory_mb': 64}},
    'regression': {'payment': {'delay_ms': 700}},
}
p = argparse.ArgumentParser()
p.add_argument('scenario', choices=PRESETS)
a = p.parse_args()
path = Path(__file__).resolve().parents[1] / 'config/faults.json'
temporary = path.with_suffix('.tmp')
temporary.write_text(json.dumps(PRESETS[a.scenario], indent=2), encoding='utf-8')
temporary.replace(path)
print(f'Active scenario: {a.scenario}. New requests read the file. Reset with: python scripts/fault.py reset')
