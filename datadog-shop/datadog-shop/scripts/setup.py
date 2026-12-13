"""Create local secrets without printing them or placing them in shell history."""
import argparse
import getpass
import os
import secrets
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument('--datadog', action='store_true', help='Prompt for an Agent API key')
a = p.parse_args()
root = Path(__file__).resolve().parents[1]
directory = root / '.secrets'
directory.mkdir(mode=0o700, exist_ok=True)
for name in ('db_admin_password', 'db_app_password', 'db_monitor_password'):
    path = directory / name
    if not path.exists():
        path.write_text(secrets.token_urlsafe(32), encoding='utf-8')
        if os.name != 'nt':
            # Parent is 0700; mount only the required files into each container.
            # Postgres and app run as distinct non-root UIDs inside containers.
            path.chmod(0o444)
keyfile = directory / 'dd_api_key'
if a.datadog:
    key = getpass.getpass('Datadog API key (hidden, US1 by default): ').strip()
    if not key:
        raise SystemExit('No key entered; existing key unchanged.')
    if keyfile.exists() and os.name != 'nt':
        keyfile.chmod(0o600)
    keyfile.write_text(key, encoding='utf-8')
elif not keyfile.exists():
    keyfile.write_text('', encoding='utf-8')
if os.name != 'nt':
    keyfile.chmod(0o444)
if not (root / '.env').exists():
    (root / '.env').write_text((root / '.env.example').read_text(), encoding='utf-8')
print('Local configuration ready. Secrets are ignored by Git; restrict Windows folder ACLs to your account.')
