"""Configuration loading for the WEC knowledge graph pipeline."""

from __future__ import annotations

from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ComplianceConfig:
    """Compliance flags that gate crawl execution."""

    allow_crawl: bool
    metadata_only: bool
    respect_robots: bool


@dataclass(frozen=True)
class CrawlConfig:
    """Network behavior configuration."""

    user_agent: str
    default_delay_seconds: float
    research_wur_delay_seconds: float
    timeout_seconds: int
    max_retries: int


@dataclass(frozen=True)
class SourceConfig:
    """Source endpoints for staff and profile resolution."""

    wec_people_url: str
    research_search_url: str


@dataclass(frozen=True)
class ScopeConfig:
    """Scope controls for included staff categories."""

    include_secretariat: bool


@dataclass(frozen=True)
class AppConfig:
    """All runtime configuration for phase 1."""

    project_name: str
    mode: str
    output_dir: Path
    compliance: ComplianceConfig
    crawl: CrawlConfig
    sources: SourceConfig
    scope: ScopeConfig


def _as_bool(value: str) -> bool:
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_config(config_path: Path) -> AppConfig:
    """Load and validate config from an INI file."""

    parser = ConfigParser()
    loaded = parser.read(config_path, encoding="utf-8")
    if not loaded:
        raise FileNotFoundError(f"Config file could not be read: {config_path}")

    output_dir = (config_path.parent.parent / parser.get("general", "output_dir")).resolve()

    compliance = ComplianceConfig(
        allow_crawl=_as_bool(parser.get("compliance", "allow_crawl")),
        metadata_only=_as_bool(parser.get("compliance", "metadata_only")),
        respect_robots=_as_bool(parser.get("compliance", "respect_robots")),
    )
    crawl = CrawlConfig(
        user_agent=parser.get("crawl", "user_agent"),
        default_delay_seconds=parser.getfloat("crawl", "default_delay_seconds"),
        research_wur_delay_seconds=parser.getfloat("crawl", "research_wur_delay_seconds"),
        timeout_seconds=parser.getint("crawl", "timeout_seconds"),
        max_retries=parser.getint("crawl", "max_retries"),
    )
    sources = SourceConfig(
        wec_people_url=parser.get("sources", "wec_people_url"),
        research_search_url=parser.get("sources", "research_search_url"),
    )
    scope = ScopeConfig(
        include_secretariat=_as_bool(parser.get("scope", "include_secretariat")),
    )

    return AppConfig(
        project_name=parser.get("general", "project_name"),
        mode=parser.get("general", "mode"),
        output_dir=output_dir,
        compliance=compliance,
        crawl=crawl,
        sources=sources,
        scope=scope,
    )


def validate_compliance(config: AppConfig) -> None:
    """Block execution if required compliance settings are not active."""

    if not config.compliance.allow_crawl:
        raise PermissionError(
            "Crawling is disabled. Set [compliance] allow_crawl = true after authorization."
        )
    if not config.compliance.metadata_only:
        raise PermissionError("Only metadata-only mode is supported.")
    if not config.compliance.respect_robots:
        raise PermissionError("robots.txt compliance must remain enabled.")
