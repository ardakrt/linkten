"""Non-destructive security reproductions against an isolated copy of production app."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import time
from unittest.mock import patch, MagicMock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))

with tempfile.TemporaryDirectory(prefix='akis-security-') as temp:
    os.environ.update(DATA_DIR=temp,SESSION_SECRET='isolated-security-check-only',MEMBERS_ADMIN_KEY='audit-only-key')
    spec=importlib.util.spec_from_file_location('audit_app',ROOT/'.private/security-audit/live-app.py')
    module=importlib.util.module_from_spec(spec)
    with patch('threading.Thread.start'):spec.loader.exec_module(module)
    module.app.config['TESTING']=True
    store=module.accounts
    owner=store.create('audit-owner@example.invalid','isolated-password-value',True)
    victim=store.create('audit-victim@example.invalid','isolated-password-value',True)
    first=module.app.test_client();second=module.app.test_client()
    def login(client,email,password='isolated-password-value',**extra):
        return client.post('/indir/api/login',json=dict(email=email,password=password),environ_overrides=extra)
    assert login(first,'audit-owner@example.invalid',REMOTE_ADDR='198.51.100.10').status_code==200
    assert login(second,'audit-victim@example.invalid',REMOTE_ADDR='198.51.100.11').status_code==200
    results={}
    url='https://www.youtube.com/watch?v=jNQXAC9IVRw'
    public=[(socket.AF_INET,socket.SOCK_STREAM,6,'',('8.8.8.8',443))]
    with patch.object(module.socket,'getaddrinfo',return_value=public):
        codes=[first.post('/indir/api/inspect',json={'url':url}).status_code for _ in range(12)]
        denied=second.post('/indir/api/inspect',json={'url':url})
    assert codes==[202]*12 and denied.status_code==429
    results['shared_queue_monopoly']=dict(owner_accepted=12,other_member_http=denied.status_code)
    key=next(iter(module.jobs))
    results['cross_member_idor_blocked']=all(second.get('/indir/api/jobs/'+key+suffix).status_code==404 for suffix in ('','/file'))
    # Revoke with the real admin method; no real media process is started.
    store.manage(owner,'revoke')
    denied=first.get('/indir/api/jobs')
    assert denied.status_code==401
    worker_queue=MagicMock();worker_queue.get.side_effect=[(key,'inspect'),SystemExit()]
    with patch.object(module,'work',worker_queue),patch.object(module,'process') as process:
        try:module.worker()
        except SystemExit:pass
    assert process.call_count==1
    results['revoked_member_work_still_dispatched']=dict(session_http=denied.status_code,worker_dispatches=process.call_count)
    store.manage(owner,'delete')
    remaining=[j for j in module.state.load() if j.get('owner')=='member:'+owner]
    assert remaining
    results['deleted_member_private_snapshots_remain']=len(remaining)
    # A different anonymous IP can exhaust the victim's per-email counter.
    attacker=module.app.test_client()
    codes=[login(attacker,'audit-victim@example.invalid','wrong-password',REMOTE_ADDR='198.51.100.20').status_code for _ in range(9)]
    valid=login(module.app.test_client(),'audit-victim@example.invalid',REMOTE_ADDR='198.51.100.21')
    assert codes==[401]*9 and valid.status_code==429
    results['targeted_email_lockout']=dict(attacker_attempts=9,victim_correct_password_http=valid.status_code)
    # A HEAD request renews retention, without a file body transfer.
    key='d'*32;folder=Path(temp)/key;folder.mkdir();(folder/'video.mp4').write_bytes(b'audit fixture only')
    old=time.time()-module.TTL-10
    module.jobs[key]=dict(id=key,owner='member:'+victim,url=url,platform='YouTube',title='Fixture',status='complete',updated=old,quality=720,size=18)
    module.NGINX_ACCEL=False
    response=second.head('/indir/api/jobs/'+key+'/file');assert response.status_code==200
    assert module.jobs[key]['updated']>old+module.TTL
    results['head_extends_file_retention_without_body']=dict(http=response.status_code,body_bytes=len(response.data))
    response.close()
    # Negative controls: arbitrary URLs, forged membership session, cross-origin writes.
    with patch.object(module.socket,'getaddrinfo',return_value=public):
        rejected=[]
        for value in ('http://youtube.com/watch?v=jNQXAC9IVRw','https://127.0.0.1/x','https://www.youtube.com.evil.invalid/watch?v=jNQXAC9IVRw','https://user:pass@youtube.com/watch?v=jNQXAC9IVRw'):
            try:module.validate_url(value)
            except ValueError:rejected.append(value)
    forged=module.app.test_client()
    with forged.session_transaction() as session:session.update(authenticated=True,owner='member:'+victim)
    results['negative_controls']=dict(untrusted_urls_rejected=len(rejected),forged_session_http=forged.get('/indir/api/jobs').status_code,
        cross_origin_http=second.post('/indir/api/queue/cancel',json={},headers={'Origin':'https://evil.invalid'}).status_code,
        internal_without_admin_key=second.get('/internal/video-statistics').status_code)
    print(json.dumps(results,ensure_ascii=False,indent=2))
