"""Phase 1 discovery: WEC staff listing and Research@WUR profile resolution."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup

from .http_client import HttpClient
from .settings import AppConfig


@dataclass
class StaffRecord:
    """Canonical staff resolution record."""

    staff_name: str
    role: str
    category: str
    wur_person_url: str
    research_profile_url: str | None
    status: str
    resolution_method: str
    notes: str


def _normalize_name(raw_name: str) -> str:
    """Normalize display names for search and matching."""

    name = re.sub(r"\s+", " ", raw_name).strip()
    return re.sub(r"\b(dr|prof|ir|msc|bsc)\.?\b", "", name, flags=re.IGNORECASE).strip()


def parse_wec_people_page(html: str) -> list[dict[str, str]]:
    """Extract WEC person entries from the main people page."""

    soup = BeautifulSoup(html, "lxml")
    entries: list[dict[str, str]] = []
    current_category: str | None = None
    section_titles = [
        "Chairholder",
        "Research and teaching",
        "Post-docs",
        "PhD students",
        "Secretariat",
    ]
    role_suffixes = [
        "Special professor",
        "Associate professor",
        "Assistant Professor",
        "Assistant professor",
        "Universitair docent",
        "Lecturer",
        "Research Officer",
        "Researcher",
        "Onderzoeker",
        "Promovendus",
        "Externe medewerker",
        "Docent",
        "Management Office Assistant",
        "Administrator",
        "Administrateur",
        "View profile page",
    ]
    role_pattern = re.compile(r"\s+(?:" + "|".join(re.escape(role) for role in role_suffixes) + r").*$", re.I)

    for node in soup.find_all(["h2", "h3", "a"]):
        if node.name in {"h2", "h3"}:
            heading = re.sub(r"\s+", " ", node.get_text(" ", strip=True))
            for section_title in section_titles:
                if re.fullmatch(re.escape(section_title), heading, flags=re.I):
                    current_category = section_title
                    break
            continue

        href = node.get("href", "").strip()
        if "/en/persons/" not in href:
            continue
        if current_category is None:
            continue

        text = re.sub(r"\s+", " ", node.get_text(" ", strip=True))
        text = role_pattern.sub("", text).strip(" ,")
        if not href or not text:
            continue

        entries.append(
            {
                "name": text,
                "category": current_category,
                "wur_person_url": urljoin("https://www.wur.nl", href),
            }
        )

    unique: dict[tuple[str, str], dict[str, str]] = {}
    for item in entries:
        key = (item["name"], item["wur_person_url"])
        unique[key] = item

    return list(unique.values())


def _extract_research_profile_from_person_page(html: str) -> str | None:
    """Extract Research@WUR profile URL from a WUR person page when present."""

    soup = BeautifulSoup(html, "lxml")
    link = soup.find("a", href=re.compile(r"^https://research\.wur\.nl/en/persons/"))
    if link and link.get("href"):
        href = link.get("href", "").strip()
        if "?search=" in href:
            return None
        return href
    return None


def _slugify_research_profile_url(staff_name: str) -> str:
    """Construct the canonical Research@WUR profile URL from a staff name."""

    normalized = _normalize_name(staff_name)
    preferred = re.search(r"\(([^)]+)\)", normalized)
    if preferred:
        surname = re.sub(r"^.*\)\s*", "", normalized).strip()
        candidate_name = f"{preferred.group(1).strip()} {surname}".strip()
    else:
        candidate_name = normalized

    candidate_name = re.sub(r"\b(dr|prof|ir|msc|bsc)\.?\b", "", candidate_name, flags=re.IGNORECASE)
    candidate_name = re.sub(r"[^A-Za-z0-9]+", "-", candidate_name).strip("-").lower()
    return f"https://research.wur.nl/en/persons/{candidate_name}"


def _resolve_via_research_search(client: HttpClient, config: AppConfig, staff_name: str) -> str | None:
    """Optional fallback resolution using Research@WUR person search endpoint."""

    query = quote(_normalize_name(staff_name))
    search_url = config.sources.research_search_url.format(query=query)

    try:
        response = client.get(search_url)
    except Exception as exc:  # noqa: BLE001
        logging.info("Research search unavailable for %s: %s", staff_name, exc)
        return None

    soup = BeautifulSoup(response.text, "lxml")

    for link in soup.find_all("a", href=True):
        href = link["href"].strip()
        if not re.search(r"^/en/persons/[^/]+/?$", href):
            continue
        candidate_name = re.sub(r"\s+", " ", link.get_text(" ", strip=True)).lower()
        if _normalize_name(staff_name).lower().split("(")[-1].replace(")", "").strip() in candidate_name:
            return urljoin("https://research.wur.nl", href)

    return None


def _is_allowed_by_scope(category: str, include_secretariat: bool) -> bool:
    """Apply scope filter for staff categories."""

    if category.lower() == "secretariat" and not include_secretariat:
        return False
    return True


def resolve_staff_profiles(client: HttpClient, config: AppConfig, people_records: Iterable[dict[str, str]]) -> list[StaffRecord]:
    """Resolve Research@WUR profiles for WEC staff."""

    resolved: list[StaffRecord] = []

    for person in people_records:
        category = person["category"]
        if not _is_allowed_by_scope(category, config.scope.include_secretariat):
            continue

        staff_name = person["name"]
        wur_url = person["wur_person_url"]
        role = "unknown"

        try:
            person_response = client.get(wur_url)
            direct_profile = _extract_research_profile_from_person_page(person_response.text)
            if not direct_profile:
                direct_profile = _slugify_research_profile_url(staff_name)

            try:
                client.get(direct_profile)
                resolved.append(
                    StaffRecord(
                        staff_name=staff_name,
                        role=role,
                        category=category,
                        wur_person_url=wur_url,
                        research_profile_url=direct_profile,
                        status="resolved",
                        resolution_method="slugified_url",
                        notes="",
                    )
                )
                continue
            except Exception as direct_exc:  # noqa: BLE001
                logging.info("Direct profile lookup failed for %s: %s", staff_name, direct_exc)

            fallback_profile = _resolve_via_research_search(client, config, staff_name)
            if fallback_profile:
                resolved.append(
                    StaffRecord(
                        staff_name=staff_name,
                        role=role,
                        category=category,
                        wur_person_url=wur_url,
                        research_profile_url=fallback_profile,
                        status="resolved",
                        resolution_method="search_fallback",
                        notes="Slugified URL unavailable; resolved via search",
                    )
                )
            else:
                resolved.append(
                    StaffRecord(
                        staff_name=staff_name,
                        role=role,
                        category=category,
                        wur_person_url=wur_url,
                        research_profile_url=None,
                        status="unresolved",
                        resolution_method="none",
                        notes="No matching Research@WUR profile found",
                    )
                )

        except Exception as exc:  # noqa: BLE001
            logging.exception("Failed resolving profile for %s", staff_name)
            resolved.append(
                StaffRecord(
                    staff_name=staff_name,
                    role=role,
                    category=category,
                    wur_person_url=wur_url,
                    research_profile_url=None,
                    status="error",
                    resolution_method="exception",
                    notes=str(exc),
                )
            )

    return resolved


def staff_records_to_json(records: Iterable[StaffRecord]) -> list[dict[str, str | None]]:
    """Convert typed records to JSON-serializable payload."""

    return [asdict(record) for record in records]
