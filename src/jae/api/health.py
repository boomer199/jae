"""Health API blueprint — reports app version, DB connectivity, and migration head."""

from typing import Any

import structlog
from flask.views import MethodView
from flask_smorest import Blueprint
from sqlalchemy import text

import jae
from jae.api.schemas.health import HealthSchema
from jae.extensions import db

blp = Blueprint("Health", __name__, url_prefix="/api/health", description="Service health")


@blp.route("")
class Health(MethodView):
    @blp.doc(operationId="getHealth")
    @blp.response(200, HealthSchema)
    def get(self) -> dict[str, Any]:
        db_ok = True
        migration_head: str | None = None
        try:
            with db.engine.connect() as conn:
                conn.execute(text("SELECT 1"))
                row = conn.execute(text("SELECT version_num FROM alembic_version")).first()
                migration_head = row[0] if row else None
        except Exception:
            structlog.get_logger("jae.health").warning("health_check_db_error", exc_info=True)
            db_ok = False
        return {"version": jae.__version__, "db_ok": db_ok, "migration_head": migration_head}
