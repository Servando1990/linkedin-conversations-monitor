from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


DEFAULT_ICP_DESCRIPTION = (
    "Boutique placement agents, sell-side advisory firms, angel networks and "
    "syndicates, high-volume direct-deal investors, growing VC firms with "
    "deal-flow overload, and UHNW investors doing direct PE/private market "
    "deals. Strong-fit prospects handle frequent inbound or outbound deal flow, "
    "have an existing investor/deal CRM or database, feel pain around manual "
    "matching, prioritization, or filtering, can connect the product to saved "
    "analyst time, better conversion, or better deal routing, and have budget "
    "or a direct cost-saving reason to pay."
)


def _parse_int(value: str | None, default: int) -> int:
    if value is None or value == "":
        return default
    return int(value)


def _parse_float(value: str | None, default: float) -> float:
    if value is None or value == "":
        return default
    return float(value)


def _parse_csv(value: str | None, default: list[str]) -> list[str]:
    if value is None or value.strip() == "":
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


def _env_str(key: str, default: str) -> str:
    value = os.getenv(key)
    if value is None or value.strip() == "":
        return default
    return value.strip()


def load_dotenv(path: str | Path = ".env") -> None:
    env_path = Path(path)
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip("'").strip('"')
        os.environ.setdefault(key, value)


@dataclass(slots=True)
class Settings:
    parallel_api_key: str | None
    parallel_base_url: str
    parallel_processor: str
    parallel_timeout_seconds: int
    parallel_result_timeout_seconds: int
    parallel_poll_interval_seconds: int
    parallel_request_retries: int
    parallel_retry_backoff_seconds: float
    parallel_retry_max_delay_seconds: float
    parallel_host_fallback_ips: list[str]
    prompt_version: str
    monitor_cadence: str
    icp_description: str
    linkedin_brief_output_dir: str
    linkedin_brief_state_path: str
    linkedin_brief_feedback_path: str
    linkedin_brief_min_score: int

    @classmethod
    def from_env(cls, env_path: str | Path = ".env") -> "Settings":
        load_dotenv(env_path)
        return cls(
            parallel_api_key=os.getenv("PARALLEL_API_KEY"),
            parallel_base_url=_env_str("PARALLEL_BASE_URL", "https://api.parallel.ai").rstrip("/"),
            parallel_processor=_env_str("PARALLEL_PROCESSOR", "base"),
            parallel_timeout_seconds=_parse_int(os.getenv("PARALLEL_TIMEOUT_SECONDS"), 900),
            parallel_result_timeout_seconds=_parse_int(os.getenv("PARALLEL_RESULT_TIMEOUT_SECONDS"), 600),
            parallel_poll_interval_seconds=_parse_int(os.getenv("PARALLEL_POLL_INTERVAL_SECONDS"), 5),
            parallel_request_retries=_parse_int(os.getenv("PARALLEL_REQUEST_RETRIES"), 8),
            parallel_retry_backoff_seconds=_parse_float(os.getenv("PARALLEL_RETRY_BACKOFF_SECONDS"), 5.0),
            parallel_retry_max_delay_seconds=_parse_float(os.getenv("PARALLEL_RETRY_MAX_DELAY_SECONDS"), 20.0),
            parallel_host_fallback_ips=_parse_csv(
                os.getenv("PARALLEL_HOST_FALLBACK_IPS"),
                ["34.149.172.212"],
            ),
            prompt_version=_env_str("PROMPT_VERSION", "linkedin_conversation_monitor_v1"),
            monitor_cadence=_env_str("MONITOR_CADENCE", "1d"),
            icp_description=_env_str("ICP_DESCRIPTION", DEFAULT_ICP_DESCRIPTION),
            linkedin_brief_output_dir=_env_str(
                "LINKEDIN_BRIEF_OUTPUT_DIR",
                "exports/linkedin_conversation_briefs",
            ),
            linkedin_brief_state_path=_env_str(
                "LINKEDIN_BRIEF_STATE_PATH",
                "state/linkedin_conversation_brief_state.json",
            ),
            linkedin_brief_feedback_path=_env_str(
                "LINKEDIN_BRIEF_FEEDBACK_PATH",
                "data/quality_feedback.json",
            ),
            linkedin_brief_min_score=_parse_int(os.getenv("LINKEDIN_BRIEF_MIN_SCORE"), 82),
        )

    def require_parallel(self) -> None:
        if not self.parallel_api_key:
            raise RuntimeError("PARALLEL_API_KEY is required for this command.")
