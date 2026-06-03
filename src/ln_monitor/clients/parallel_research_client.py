from __future__ import annotations

from typing import Any

from ln_monitor.clients.parallel_client_utils import build_parallel_client, with_parallel_retry
from ln_monitor.config import Settings


class ParallelResearchClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = build_parallel_client(self.settings)
        return self._client

    def search(
        self,
        *,
        objective: str,
        queries: list[str],
        max_chars_total: int = 12000,
        include_domains: list[str] | None = None,
    ) -> dict[str, Any]:
        advanced_settings: dict[str, Any] = {}
        if include_domains:
            advanced_settings["source_policy"] = {"include_domains": include_domains}
        result = with_parallel_retry(
            lambda: self.client.search(
                search_queries=queries,
                objective=objective,
                max_chars_total=max_chars_total,
                mode="advanced",
                advanced_settings=advanced_settings or None,
            ),
            settings=self.settings,
            action="running a Parallel search",
        )
        return result.to_dict()

    def extract(
        self,
        *,
        urls: list[str],
        objective: str,
        session_id: str | None = None,
        max_chars_total: int = 16000,
    ) -> dict[str, Any]:
        if not urls:
            return {"results": [], "errors": []}
        result = with_parallel_retry(
            lambda: self.client.extract(
                urls=urls[:10],
                objective=objective,
                session_id=session_id,
                max_chars_total=max_chars_total,
            ),
            settings=self.settings,
            action="running a Parallel extract",
        )
        return result.to_dict()
