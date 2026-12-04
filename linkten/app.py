"""Linkten Flask application composition root."""
import os
import sys

from . import network_guard
from .admin_routes import register_admin
from .auth_routes import register_auth
from .job_routes import register_jobs
from .legal import register_legal
from .media_pipeline import register_media_pipeline
from .process_runner import register_process_runner
from .quota_policy import register_quota_policy
from .runtime_config import init_runtime
from .shortcut_routes import register_shortcuts
from .subscription_routes import register_subscriptions
from .url_rules import register_url_rules
from .web_routes import register_web

network_guard.install()
ctx = sys.modules[__name__]
init_runtime(ctx)
for _register in (
    register_quota_policy,
    register_url_rules,
    register_process_runner,
    register_media_pipeline,
    register_web,
    register_auth,
    register_admin,
    register_subscriptions,
    register_jobs,
    register_shortcuts,
):
    _register(ctx)
register_legal(ctx.app, ctx.BASE, ctx=ctx)

if os.environ.get('AKIS_SKIP_WORKERS') != '1':
    ctx.start_background_services()
