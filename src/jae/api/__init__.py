"""API package — registers all Flask-Smorest blueprints onto the app's Api instance."""

from flask_smorest import Api

from jae.api.auth import blp as auth_blp
from jae.api.health import blp as health_blp


def register_blueprints(api: Api) -> None:
    api.register_blueprint(health_blp)
    api.register_blueprint(auth_blp)

    from jae.api.settings_core import blp as settings_core_blp

    api.register_blueprint(settings_core_blp)

    from jae.api.settings_config import blp as settings_config_blp

    api.register_blueprint(settings_config_blp)
