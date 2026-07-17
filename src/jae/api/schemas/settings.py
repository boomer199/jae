from marshmallow import Schema, fields, validate

MODEL_CHOICES = ["claude-haiku-4-5", "claude-sonnet-5", "claude-opus-4-8"]


class ProfileSchema(Schema):
    facts = fields.String(load_default="")
    resume_text = fields.String(load_default="")


class ApiKeyStatusSchema(Schema):
    configured = fields.Boolean()
    last4 = fields.String(allow_none=True)


class ValidationSchema(Schema):
    ok = fields.Boolean()
    error = fields.String(allow_none=True)


class ApiKeyPutSchema(Schema):
    key = fields.String(required=True, validate=validate.Length(min=8))


class ApiKeyResultSchema(Schema):
    configured = fields.Boolean()
    last4 = fields.String(allow_none=True)
    validation = fields.Nested(ValidationSchema)


class ModelsSchema(Schema):
    default_model_scoring = fields.String(required=True, validate=validate.OneOf(MODEL_CHOICES))
    default_model_drafting = fields.String(required=True, validate=validate.OneOf(MODEL_CHOICES))


class ModelsResultSchema(ModelsSchema):
    choices = fields.List(fields.String())
