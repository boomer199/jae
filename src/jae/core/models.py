from sqlalchemy.orm import Mapped, mapped_column

from jae.extensions import db


class AppMeta(db.Model):  # type: ignore[name-defined, misc]
    """Key-value store proving the migration chain end to end."""

    __tablename__ = "app_meta"

    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    value: Mapped[str] = mapped_column(default="")
