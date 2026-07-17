from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import ai, answers, applications, auth, client_config, license, me, runs, telemetry, usage
from app.api.v1.admin import ai_config as admin_ai_config
from app.api.v1.admin import client_config as admin_client_config
from app.api.v1.admin import logs as admin_logs
from app.api.v1.admin import plans as admin_plans
from app.api.v1.admin import stats as admin_stats
from app.api.v1.admin import subscriptions as admin_subscriptions
from app.api.v1.admin import users as admin_users

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(license.router)
api_router.include_router(client_config.router)
api_router.include_router(ai.router)
api_router.include_router(answers.router)
api_router.include_router(runs.router)
api_router.include_router(applications.router)
api_router.include_router(usage.router)
api_router.include_router(telemetry.router)

admin_router = APIRouter(prefix="/admin")
admin_router.include_router(admin_users.router)
admin_router.include_router(admin_plans.router)
admin_router.include_router(admin_subscriptions.router)
admin_router.include_router(admin_logs.router)
admin_router.include_router(admin_stats.router)
admin_router.include_router(admin_client_config.router)
admin_router.include_router(admin_ai_config.router)
api_router.include_router(admin_router)
