"""Templated verify/reset emails: builds the SPA link from FRONTEND_BASE_URL and a signed token,
renders a shared plain+HTML body, and hands off to the SES sender (best-effort)."""

from urllib.parse import urlencode

from flask import current_app

from jae.mail import ses


def _link(path: str, token: str) -> str:
    base = str(current_app.config["FRONTEND_BASE_URL"]).rstrip("/")
    return f"{base}{path}?{urlencode({'token': token})}"


def send_templated_email(
    to: str, subject: str, heading: str, intro: str, cta: str, url: str
) -> bool:
    """Render a minimal plain+HTML transactional email around a single call-to-action link and
    send it via SES. The raw URL is included in the text part so no-HTML clients still work."""
    text = f"{heading}\n\n{intro}\n\n{cta}: {url}\n"
    ignore = "If you didn't request this, you can ignore this email."
    html = (
        f'<p style="font-weight:600">{heading}</p>'
        f"<p>{intro}</p>"
        f'<p><a href="{url}">{cta}</a></p>'
        f'<p style="color:#888;font-size:12px">{ignore}</p>'
    )
    return ses.send_email(to, subject, html, text)


def send_verification_email(to: str, token: str) -> bool:
    url = _link("/verify-email", token)
    return send_templated_email(
        to,
        subject="Verify your JAE email",
        heading="Confirm your email",
        intro="Confirm this address to finish setting up your JAE account.",
        cta="Verify email",
        url=url,
    )


def send_password_reset_email(to: str, token: str) -> bool:
    url = _link("/reset-password", token)
    return send_templated_email(
        to,
        subject="Reset your JAE password",
        heading="Reset your password",
        intro="We received a request to reset your JAE password. This link expires in one hour.",
        cta="Reset password",
        url=url,
    )
