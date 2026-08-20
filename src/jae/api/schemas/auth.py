"""Marshmallow schemas for the auth API: register/login payloads and token/user responses."""

from marshmallow import Schema, fields, validate


class RegisterSchema(Schema):
    email = fields.Email(required=True)
    password = fields.String(required=True, validate=validate.Length(min=8))
    display_name = fields.String(required=True, validate=validate.Length(min=1))


class LoginSchema(Schema):
    email = fields.Email(required=True)
    password = fields.String(required=True)


class UserSchema(Schema):
    id = fields.Integer()
    email = fields.String()
    display_name = fields.String()
    email_verified = fields.Boolean()


class VerifyEmailQuerySchema(Schema):
    token = fields.String(required=True)


class VerifyEmailResultSchema(Schema):
    email_verified = fields.Boolean()


class PasswordResetRequestSchema(Schema):
    email = fields.Email(required=True)


class PasswordResetConfirmSchema(Schema):
    token = fields.String(required=True)
    new_password = fields.String(required=True, validate=validate.Length(min=8))


class StatusSchema(Schema):
    status = fields.String()


class SetupSchema(Schema):
    has_api_key = fields.Boolean()
    role_type_count = fields.Integer()
    is_admin = fields.Boolean()


class TokenPairSchema(Schema):
    access = fields.String()
    refresh = fields.String()
    user = fields.Nested(UserSchema)


class AccessSchema(Schema):
    access = fields.String()


class MeSchema(Schema):
    user = fields.Nested(UserSchema)
    setup = fields.Nested(SetupSchema)
