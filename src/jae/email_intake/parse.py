"""Parses an inbound email's raw From header into (address, lowercased domain), handling both
"Name <addr@domain>" and bare "addr@domain" forms via the stdlib email.utils parser."""

from email.utils import parseaddr


def parse_address(from_field: str) -> tuple[str, str]:
    """Return (email address, lowercased domain). Both address and domain are lowercased --
    email addresses are conventionally case-insensitive and from_domain is used for
    case-sensitive-unsafe host comparisons downstream."""
    _, addr = parseaddr(from_field)
    addr = addr.strip().lower()
    domain = addr.rsplit("@", 1)[-1] if "@" in addr else ""
    return addr, domain
