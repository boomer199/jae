"""AtsAdapter template: shared fetch()/health_check() for keyless-ATS sources.

Subclasses supply the board URL, how to iterate the raw payload, and how to
parse one raw item; fetch() never raises (errors are logged and swallowed).
"""

from typing import Any

from jae.scraping.base import FetchOptions, RawJobData, SourceAdapter
from jae.scraping.http import get_json as get_json

__all__ = ["AtsAdapter", "get_json"]


class AtsAdapter(SourceAdapter):
    def _board_url(self, config: dict[str, Any]) -> str:
        raise NotImplementedError

    def _iter_raw(self, payload: Any) -> list[dict[str, Any]]:
        raise NotImplementedError

    def _parse_item(self, raw: dict[str, Any], source: Any) -> RawJobData | None:
        raise NotImplementedError

    def fetch(self, source: Any, opts: FetchOptions) -> list[RawJobData]:
        out: list[RawJobData] = []
        try:
            payload = get_json(self._board_url(source.config), timeout=opts.timeout)
            if payload is None:
                return out
            for raw in self._iter_raw(payload):
                if len(out) >= opts.max_items:
                    break
                item = self._parse_item(raw, source)
                if item is not None:
                    out.append(item)
        except Exception:
            import structlog

            structlog.get_logger("jae.scraping").warning(
                "adapter_fetch_error", source_type=self.source_type, exc_info=True
            )
        return out

    def health_check(self, source: Any) -> bool:
        try:
            return get_json(self._board_url(source.config), timeout=5.0) is not None
        except Exception:
            return False
