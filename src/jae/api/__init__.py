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

    from jae.api.sources import blp as sources_blp

    api.register_blueprint(sources_blp)

    from jae.api.source_suggestions import blp as source_suggestions_blp

    api.register_blueprint(source_suggestions_blp)

    from jae.api.admin import blp as admin_blp

    api.register_blueprint(admin_blp)

    from jae.api.discovery import blp as discovery_blp

    api.register_blueprint(discovery_blp)

    from jae.api.jobs import blp as jobs_blp

    api.register_blueprint(jobs_blp)

    from jae.api.scoring import blp as scoring_blp

    api.register_blueprint(scoring_blp)

    from jae.api.spend import blp as spend_blp

    api.register_blueprint(spend_blp)

    from jae.api.stages import blp as stages_blp

    api.register_blueprint(stages_blp)

    from jae.api.tags import blp as tags_blp

    api.register_blueprint(tags_blp)

    from jae.api.triage import blp as triage_blp

    api.register_blueprint(triage_blp)

    from jae.api.applications import blp as applications_blp

    api.register_blueprint(applications_blp)

    from jae.api.followup_rules import blp as followup_rules_blp

    api.register_blueprint(followup_rules_blp)

    from jae.api.followups import blp as followups_blp

    api.register_blueprint(followups_blp)

    from jae.api.drafting import blp as drafting_blp

    api.register_blueprint(drafting_blp)

    from jae.api.budget import blp as budget_blp

    api.register_blueprint(budget_blp)

    from jae.api.favorites import blp as favorites_blp

    api.register_blueprint(favorites_blp)

    from jae.api.contacts import blp as contacts_blp

    api.register_blueprint(contacts_blp)

    from jae.api.watch_rules import blp as watch_rules_blp

    api.register_blueprint(watch_rules_blp)

    from jae.api.channels import blp as channels_blp

    api.register_blueprint(channels_blp)

    from jae.api.email_inbound import blp as email_inbound_blp

    api.register_blueprint(email_inbound_blp)

    from jae.api.emails import blp as emails_blp

    api.register_blueprint(emails_blp)

    from jae.api.email_settings import blp as email_settings_blp

    api.register_blueprint(email_settings_blp)

    from jae.api.notification_settings import blp as notification_settings_blp

    api.register_blueprint(notification_settings_blp)

    from jae.api.pipeline_automation import blp as pipeline_automation_blp

    api.register_blueprint(pipeline_automation_blp)

    from jae.api.dashboard import blp as dashboard_blp

    api.register_blueprint(dashboard_blp)

    from jae.api.insights import blp as insights_blp

    api.register_blueprint(insights_blp)

    from jae.api.materials import applications_blp as application_materials_blp
    from jae.api.materials import blp as materials_blp

    api.register_blueprint(materials_blp)
    api.register_blueprint(application_materials_blp)
