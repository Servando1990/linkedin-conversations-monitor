from __future__ import annotations

from typing import Any

import httpx
from parallel import APIStatusError

from ln_monitor.clients.parallel_client_utils import build_parallel_client, with_parallel_retry
from ln_monitor.config import Settings


class ParallelMonitorClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._client = None

    @property
    def client(self):
        if self._client is None:
            self._client = build_parallel_client(self.settings)
        return self._client

    def _get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        response = with_parallel_retry(
            lambda: self.client.get(
                path,
                cast_to=httpx.Response,
                options={"params": params or {}},
            ),
            settings=self.settings,
            action=f"fetching monitor data from {path}",
        )
        if not response.content:
            return None
        return response.json()

    def _post(self, path: str, *, body: dict[str, Any]) -> Any:
        response = with_parallel_retry(
            lambda: self.client.post(path, cast_to=httpx.Response, body=body),
            settings=self.settings,
            action=f"posting monitor data to {path}",
        )
        if not response.content:
            return None
        return response.json()

    def create_monitor(
        self,
        *,
        query: str,
        webhook_url: str | None = None,
        cadence: str | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        payload = {
            "query": query,
            "frequency": _normalize_monitor_frequency(cadence or self.settings.monitor_cadence),
            "metadata": _clean_monitor_metadata(metadata or {}),
        }
        if webhook_url:
            payload["webhook"] = {
                "url": webhook_url,
                "event_types": ["monitor.event.detected"],
            }
        try:
            return self._post("/v1alpha/monitors", body=payload)
        except APIStatusError as exc:
            response_text = exc.response.text.lower() if exc.response else ""
            if exc.status_code == 422 and "cadence" in response_text:
                fallback_payload = dict(payload)
                fallback_payload["cadence"] = _normalize_monitor_cadence(cadence or self.settings.monitor_cadence)
                fallback_payload.pop("frequency", None)
                return self._post("/v1alpha/monitors", body=fallback_payload)
            raise

    def build_event_stream_monitor_payload(
        self,
        *,
        query: str,
        frequency: str | None = None,
        processor: str | None = None,
        webhook_url: str | None = None,
        include_backfill: bool = False,
        output_schema: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        source_policy: dict[str, Any] | None = None,
        location: str | None = None,
    ) -> dict[str, Any]:
        settings: dict[str, Any] = {
            "query": query,
            "include_backfill": include_backfill,
        }
        if output_schema:
            settings["output_schema"] = output_schema
        advanced_settings: dict[str, Any] = {}
        if source_policy:
            advanced_settings["source_policy"] = source_policy
        if location:
            advanced_settings["location"] = location
        if advanced_settings:
            settings["advanced_settings"] = advanced_settings

        payload: dict[str, Any] = {
            "type": "event_stream",
            "frequency": _normalize_monitor_frequency(frequency or self.settings.monitor_cadence),
            "processor": processor or self.settings.parallel_processor,
            "settings": settings,
            "metadata": _clean_monitor_metadata(metadata or {}),
        }
        if webhook_url:
            payload["webhook"] = {
                "url": webhook_url,
                "event_types": ["monitor.event.detected"],
            }
        return payload

    def create_event_stream_monitor(
        self,
        *,
        query: str,
        frequency: str | None = None,
        processor: str | None = None,
        webhook_url: str | None = None,
        include_backfill: bool = False,
        output_schema: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        source_policy: dict[str, Any] | None = None,
        location: str | None = None,
    ) -> dict[str, Any]:
        payload = self.build_event_stream_monitor_payload(
            query=query,
            frequency=frequency,
            processor=processor,
            webhook_url=webhook_url,
            include_backfill=include_backfill,
            output_schema=output_schema,
            metadata=metadata,
            source_policy=source_policy,
            location=location,
        )
        try:
            return self._post("/v1/monitors", body=payload)
        except APIStatusError as exc:
            response_text = exc.response.text.lower() if exc.response else ""
            if exc.status_code == 422 and "output_schema" in response_text:
                fallback_payload = dict(payload)
                fallback_settings = dict(fallback_payload["settings"])
                fallback_settings.pop("output_schema", None)
                fallback_payload["settings"] = fallback_settings
                return self._post("/v1/monitors", body=fallback_payload)
            raise

    def list_monitors(self, *, limit: int | None = None, cursor: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, Any] = {}
        if limit is not None:
            params["limit"] = limit
        if cursor:
            params["monitor_id"] = cursor
        return self._get("/v1alpha/monitors", params=params)

    def get_monitor(self, monitor_id: str) -> dict[str, Any]:
        return self._get(f"/v1alpha/monitors/{monitor_id}")

    def list_events(
        self,
        monitor_id: str,
        *,
        limit: int | None = None,
        include_completions: bool = False,
        cursor: str | None = None,
        event_group_id: str | None = None,
    ) -> dict[str, Any]:
        params: dict[str, Any] = {}
        if limit is not None:
            params["limit"] = limit
        if include_completions:
            params["include_completions"] = "true"
        if cursor:
            params["cursor"] = cursor
        if event_group_id:
            params["event_group_id"] = event_group_id
        return self._get(f"/v1/monitors/{monitor_id}/events", params=params)

    def get_event_group(self, monitor_id: str, event_group_id: str) -> dict[str, Any]:
        return self._get(
            f"/v1alpha/monitors/{monitor_id}/event_groups/{event_group_id}",
        )


def _clean_monitor_metadata(metadata: dict[str, Any]) -> dict[str, str]:
    return {
        str(key): str(value)
        for key, value in metadata.items()
        if value is not None
    }


def _normalize_monitor_frequency(value: str) -> str:
    normalized = value.strip().lower()
    aliases = {
        "hourly": "1h",
        "daily": "1d",
        "weekly": "1w",
        "every_two_weeks": "2w",
        "every two weeks": "2w",
    }
    return aliases.get(normalized, normalized)


def _normalize_monitor_cadence(value: str) -> str:
    normalized = value.strip().lower()
    aliases = {
        "1h": "hourly",
        "24h": "daily",
        "1d": "daily",
        "7d": "weekly",
        "1w": "weekly",
        "14d": "every_two_weeks",
        "2w": "every_two_weeks",
    }
    return aliases.get(normalized, normalized)
