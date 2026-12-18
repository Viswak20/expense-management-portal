#!/bin/bash
# Runs on the EC2 instance after the new code is copied to /opt/expense-portal/app.
# All settings are hardcoded in config/settings.py (no env file).
set -euo pipefail

# No keyboard input in an automated deploy: anything that tries to prompt
# (an editor, a yes/no question) fails immediately instead of hanging until the timeout.
exec < /dev/null
export EDITOR=false VISUAL=false PAGER=cat SYSTEMD_PAGER=cat

# One-time server setup (safe to repeat): the user gunicorn runs as, and the data
# folder for the database and receipts. settings.py detects the server by this
# folder, so it must exist before migrate runs.
echo "==> setup"
id expense >/dev/null 2>&1 || useradd --system --no-create-home --shell /sbin/nologin expense
mkdir -p /var/lib/expense-portal/media

cd /opt/expense-portal/app
PY=/opt/expense-portal/venv/bin/python

echo "==> pip install";    $PY -m pip install -q -r requirements.txt
echo "==> migrate";        $PY manage.py migrate --noinput
echo "==> collectstatic";  $PY manage.py collectstatic --noinput
chown -R expense:expense /var/lib/expense-portal

echo "==> restart";        systemctl restart expense-portal
echo "==> done"
