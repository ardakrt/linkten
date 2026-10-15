"""Broker denial checks, runtime metadata, and scoped security-backup retention policy."""
import importlib.metadata
import json
import subprocess
from pathlib import Path

result={}
script="""import sys;sys.path.insert(0,'/opt/jellypanel-web');from dashboard_rpc import call
try:call('arbitrary.shell','id')
except ValueError:print('denied')
"""
output=subprocess.check_output(['/usr/sbin/runuser','-u','jellypanel-web','--','/usr/bin/python3','-c',script],text=True).strip()
assert output=='denied';result['broker_arbitrary_operation_denied']=True
script="""import socket
s=socket.socket(socket.AF_UNIX)
try:s.connect('/run/jellypanel-admin/admin.sock');print('unexpected')
except PermissionError:print('denied')
"""
output=subprocess.check_output(['/usr/sbin/runuser','-u','videodl','--','/usr/bin/python3','-c',script],text=True).strip()
assert output=='denied';result['broker_wrong_uid_denied']=True
result['packages']={name:importlib.metadata.version(name) for name in ('Flask','gunicorn','Werkzeug')}
result['services']=subprocess.check_output(['systemctl','is-active','video-downloader','dashboard','jellypanel-admin','minecraft','jellyfin'],text=True).splitlines()
assert result['services']==['active']*5
Path('/opt/backups/akis-security-20261015/members.sqlite3').chmod(0o600)
Path('/opt/backups/akis-security-20261015/jobs.sqlite3').chmod(0o600)
policy=Path('/etc/tmpfiles.d/akis-security-backup.conf')
policy.write_text('d /opt/backups/akis-security-20261015 0700 root root 7d -\n')
policy.chmod(0o644)
result['security_backup_retention_days']=7
print(json.dumps(result,indent=2))
