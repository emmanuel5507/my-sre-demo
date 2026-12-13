"""Offline JSON/YAML parsing and Datadog API model validation; no credentials."""
import json
from pathlib import Path
import yaml
from datadog_api_client import ApiClient, Configuration
from datadog_api_client.v1.model.dashboard import Dashboard
from datadog_api_client.v1.model.monitor import Monitor
from datadog_api_client.v1.model.service_level_objective_request import ServiceLevelObjectiveRequest

root = Path(__file__).resolve().parents[1]
for path in root.rglob('*.yaml'):
    if '.venv' not in path.parts:
        list(yaml.safe_load_all(path.read_text(encoding='utf-8')))
for path in (root/'datadog').rglob('*.json'):
    json.loads(path.read_text(encoding='utf-8'))
client = ApiClient(Configuration())
for name, model in [('dashboard.json', Dashboard), ('slo.json', ServiceLevelObjectiveRequest)]:
    client.deserialize((root/'datadog'/name).read_text(encoding='utf-8'), (model,), True)
    print('SCHEMA PASS', name)
for filename in ('monitors.json', 'monitors-k8s.json'):
    for data in json.loads((root/'datadog'/filename).read_text()):
        client.deserialize(json.dumps(data), (Monitor,), True)
    print('SCHEMA PASS', filename)
print('JSON/YAML and SDK schema checks passed. Account-side query validation still requires credentials.')
