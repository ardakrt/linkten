"""Unprivileged HTTP frontend. All privileged calls use the fixed local protocol."""
import os
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,'/opt/jellyfin')
import gateway_core as core
from dashboard_rpc import call

credentials=Path(os.environ['CREDENTIALS_DIRECTORY'])
core.ADMIN_PASS_FILE=credentials/'admin-password'
core.video_members.KEY=credentials/'members-key'
core.collect_all_data=lambda:call('collect')
core.telemetry=SimpleNamespace(logs=lambda source:call('logs',source))
core.review=SimpleNamespace(listing=lambda query:call('review.listing',query),search=lambda query:call('review.search',query),decide=lambda body:call('review.decide',body))
core.ai_tmdb=SimpleNamespace(status=lambda ident=None:call('ai.status',ident),start=lambda body:call('ai.start',body),stop=lambda:call('ai.stop'))
core.insights=SimpleNamespace(playback=lambda _:call('insights.playback'),backups=lambda _:call('insights.backups'),history=lambda **kw:call('insights.history',**kw),undo_action=lambda ident:call('insights.undo',ident))
core.panel_chat=SimpleNamespace(respond=lambda session,body,_:call('chat.respond',session,body),confirm=lambda session,body,_:call('chat.confirm',session,body))
core.run()
