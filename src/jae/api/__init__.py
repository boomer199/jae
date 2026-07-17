from flask_smorest import Api

from jae.api.health import blp as health_blp


def register_blueprints(api: Api) -> None:
    api.register_blueprint(health_blp)
