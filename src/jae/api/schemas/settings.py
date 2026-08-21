"""Marshmallow schemas for the settings API: profile, AI provider + API key, models, config rows."""

from marshmallow import Schema, fields, validate

from jae.ai.provider import ALL_MODEL_CHOICES, PROVIDER_CHOICES

# Anthropic-only default set (kept for callers that still reference it); model *validation* accepts
# any known provider's model via ALL_MODEL_CHOICES, so an outright-unknown id still 422s.
MODEL_CHOICES = ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-5", "claude-fable-5"]


class ProfileSchema(Schema):
    # load_default=None so PUT is a PARTIAL update — an absent field is left unchanged rather than
    # wiped. This lets the Candidate Profile page's "facts" editor and the structured-profile editor
    # each save just their own slice without clobbering the other. Dump is unaffected (returns the
    # stored value). See settings_core.Profile.put.
    facts = fields.String(load_default=None)
    resume_text = fields.String(load_default=None)
    # Free-form, frontend-populated vialis-style profile (identity, languages,
    # frameworks_and_tools, domains, locations, company prefs, compensation, work_style,
    # projects, aspirations) — deliberately not schema'd key-by-key, see scoring/profile.py.
    structured_profile = fields.Dict(load_default=None)


class ApiKeyStatusSchema(Schema):
    configured = fields.Boolean()
    last4 = fields.String(allow_none=True)
    provider = fields.String()


class ValidationSchema(Schema):
    ok = fields.Boolean()
    error = fields.String(allow_none=True)


class ApiKeyPutSchema(Schema):
    key = fields.String(required=True, validate=validate.Length(min=8))
    # Optional: omit to keep the current provider (anthropic by default). Switching provider resets
    # the default scoring/drafting models to that provider's defaults (see settings_core.put).
    provider = fields.String(load_default=None, validate=validate.OneOf(PROVIDER_CHOICES))


class ApiKeyResultSchema(Schema):
    configured = fields.Boolean()
    last4 = fields.String(allow_none=True)
    provider = fields.String()
    validation = fields.Nested(ValidationSchema)


class ProviderInfoSchema(Schema):
    """One selectable AI provider and its model menu — lets the settings UI build the provider
    <select> and repopulate the model dropdowns client-side when the provider changes."""

    key = fields.String()
    label = fields.String()
    models = fields.List(fields.String())


class ModelsSchema(Schema):
    default_model_scoring = fields.String(required=True, validate=validate.OneOf(ALL_MODEL_CHOICES))
    default_model_drafting = fields.String(
        required=True, validate=validate.OneOf(ALL_MODEL_CHOICES)
    )


class ModelsResultSchema(ModelsSchema):
    choices = fields.List(fields.String())
    provider = fields.String()
    providers = fields.List(fields.Nested(ProviderInfoSchema))


class WritingSampleSchema(Schema):
    id = fields.Integer(dump_only=True)
    kind = fields.String(
        required=True, validate=validate.OneOf(["cover_letter", "outreach", "bio"])
    )
    title = fields.String(required=True)
    body = fields.String(load_default="")


class CoverLetterImportSchema(Schema):
    """First-run setup payload: several prior cover letters pasted into one blob, separated by a
    line containing only `---`; the server splits it into one WritingSample per letter."""

    text = fields.String(required=True)


class RoleTypeSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(required=True)
    display_name = fields.String(required=True)
    is_active = fields.Boolean(load_default=True)


class RoleTypePatchSchema(Schema):
    display_name = fields.String()
    is_active = fields.Boolean()


class StageSchema(Schema):
    id = fields.Integer(dump_only=True)
    key = fields.String(required=True)
    display_name = fields.String(required=True)
    order = fields.Integer(dump_only=True)
    group = fields.String(
        attribute="group_",
        required=True,
        validate=validate.OneOf(["open", "interview", "offer", "closed"]),
    )


class StagePatchSchema(Schema):
    display_name = fields.String()


class StageOrderSchema(Schema):
    ordered_ids = fields.List(fields.Integer(), required=True)


class TagSchema(Schema):
    id = fields.Integer(dump_only=True)
    name = fields.String(required=True)
    color = fields.String(load_default="#6E5DE7")


class TagPatchSchema(Schema):
    name = fields.String()
    color = fields.String()
