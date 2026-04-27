"""Publication scraping for Research@WUR staff profiles."""

from __future__ import annotations

import logging
import re
from dataclasses import asdict, dataclass, field
from typing import Iterable
from unicodedata import normalize
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .http_client import HttpClient


_NOISE_CLASS_PATTERN = re.compile(r"(?:^|\b)(publication-status|publication-link|relations)(?:\b|$)", re.I)


@dataclass
class PublicationRecord:
    """Canonical publication record collected from a staff profile."""

    author: str
    title: str
    abstract: str | None
    keywords: list[str]
    publication_url: str
    source_profile_url: str
    publication_year: int | None = None
    author_list: list[str] = field(default_factory=list)
    group_author_positions: list[dict[str, str | int]] = field(default_factory=list)
    source_urls: list[str] = field(default_factory=list)


def _clean_text(value: str | None) -> str | None:
    if value is None:
        return None
    text = re.sub(r"\s+", " ", value).strip()
    return text or None


def _split_keywords(raw_keywords: Iterable[str]) -> list[str]:
    keywords: list[str] = []
    for raw_keyword in raw_keywords:
        for keyword in re.split(r"[,;]", raw_keyword):
            cleaned = _clean_text(keyword)
            if cleaned:
                keywords.append(cleaned)

    deduped: list[str] = []
    seen: set[str] = set()
    for keyword in keywords:
        lowered = keyword.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        deduped.append(keyword)
    return deduped


def _extract_meta_values(soup: BeautifulSoup, names: Iterable[str]) -> list[str]:
    values: list[str] = []
    for name in names:
        for meta in soup.find_all("meta", attrs={"name": name}):
            content = meta.get("content")
            if content:
                values.append(content)
    return values


def _has_noise_ancestor(element) -> bool:
    node = element
    while node is not None:
        classes = node.get("class", []) if hasattr(node, "get") else []
        if any(_NOISE_CLASS_PATTERN.search(class_name) for class_name in classes):
            return True
        node = node.parent if hasattr(node, "parent") else None
    return False


def _collect_texts_from_selectors(soup: BeautifulSoup, selectors: Iterable[str]) -> list[str]:
    values: list[str] = []
    for selector in selectors:
        for element in soup.select(selector):
            if _has_noise_ancestor(element):
                continue
            text = _clean_text(element.get_text(" ", strip=True))
            if text:
                values.append(text)
    return values


def _extract_first_from_selectors(soup: BeautifulSoup, selectors: Iterable[str]) -> str | None:
    for value in _collect_texts_from_selectors(soup, selectors):
        if value:
            return value
    return None


def _extract_title(soup: BeautifulSoup) -> str | None:
    scoped_title = _extract_first_from_selectors(
        soup,
        [
            ".rendering_academicpublication_portal-title span",
            '[data-test="title"]',
        ],
    )
    if scoped_title:
        return scoped_title

    title_meta = soup.find("meta", attrs={"name": "citation_title"})
    if title_meta and title_meta.get("content"):
        return _clean_text(title_meta["content"])

    heading = soup.find("h1")
    if heading and not _has_noise_ancestor(heading):
        return _clean_text(heading.get_text(" ", strip=True))

    return None


def _extract_abstract(soup: BeautifulSoup) -> str | None:
    scoped_abstract = _extract_first_from_selectors(
        soup,
        [
            ".abstract .textblock",
            '[data-test="abstract"]',
        ],
    )
    if scoped_abstract:
        return scoped_abstract

    abstract_meta = soup.find("meta", attrs={"name": "citation_abstract"})
    if abstract_meta and abstract_meta.get("content"):
        return _clean_text(abstract_meta["content"])

    heading = soup.find(["h2", "h3", "h4"], string=re.compile(r"^abstract$", re.I))
    if heading and not _has_noise_ancestor(heading):
        for sibling in heading.find_all_next():
            if sibling.name in {"h1", "h2", "h3", "h4"} and sibling is not heading:
                break
            if _has_noise_ancestor(sibling):
                continue
            if sibling.name in {"p", "div", "section"}:
                text = _clean_text(sibling.get_text(" ", strip=True))
                if text:
                    return text

    abstract_block = soup.find(class_=re.compile(r"abstract", re.I))
    if abstract_block and not _has_noise_ancestor(abstract_block):
        text = _clean_text(abstract_block.get_text(" ", strip=True))
        if text:
            return text

    return None


def _extract_fingerprint_keywords(soup: BeautifulSoup) -> list[str]:
    return _collect_texts_from_selectors(
        soup,
        [
            ".fingerprint-group .concept",
            '[data-test*="fingerprint"] .concept',
            '[data-test*="fingerprint"]',
        ],
    )


def _extract_keywords(soup: BeautifulSoup) -> list[str]:
    raw_keywords = _collect_texts_from_selectors(
        soup,
        [
            ".keyword-group .keyword",
            '[data-test="keyword"]',
            '[data-test="keywords"]',
            '[data-test*="keyword"] .keyword',
        ],
    )

    if not raw_keywords:
        raw_keywords = _extract_meta_values(soup, ["citation_keywords", "citation_keyword"])

    if not raw_keywords:
        keyword_heading = soup.find(
            ["h2", "h3", "h4", "span", "label"],
            string=re.compile(r"keywords?|author keywords?|descriptors?", re.I),
        )
        if keyword_heading and not _has_noise_ancestor(keyword_heading):
            container = keyword_heading.find_next(["ul", "p", "div"])
            if container and not _has_noise_ancestor(container):
                raw_keywords.append(container.get_text(" ", strip=True))

    raw_keywords.extend(_extract_fingerprint_keywords(soup))

    return _split_keywords(raw_keywords)


def _extract_publication_year(soup: BeautifulSoup) -> int | None:
    year_sources = _extract_meta_values(
        soup,
        [
            "citation_publication_date",
            "citation_online_date",
            "citation_date",
            "citation_year",
            "dc.date",
        ],
    )

    for source in year_sources:
        match = re.search(r"\b(19|20)\d{2}\b", source)
        if match:
            return int(match.group(0))

    page_text = soup.get_text(" ", strip=True)
    match = re.search(r"\b(19|20)\d{2}\b", page_text)
    if match:
        return int(match.group(0))

    return None


def _extract_author_list(soup: BeautifulSoup) -> list[str]:
    raw_authors = _extract_meta_values(soup, ["citation_author", "dc.creator"])

    if not raw_authors:
        author_heading = soup.find(
            ["h2", "h3", "h4", "span", "label", "strong"],
            string=re.compile(r"^authors?$", re.I),
        )
        if author_heading:
            container = author_heading.find_next(["ul", "ol", "p", "div"])
            if container:
                if container.name in {"ul", "ol"}:
                    for item in container.find_all("li"):
                        text = _clean_text(item.get_text(" ", strip=True))
                        if text:
                            raw_authors.append(text)
                else:
                    text = _clean_text(container.get_text(" ", strip=True))
                    if text:
                        raw_authors.extend(re.split(r"\s*(?:,|;|\band\b)\s*", text))

    authors: list[str] = []
    seen: set[str] = set()
    for raw_author in raw_authors:
        cleaned = _clean_text(raw_author)
        if not cleaned:
            continue
        lowered = cleaned.lower()
        if lowered in seen:
            continue
        seen.add(lowered)
        authors.append(cleaned)

    return authors


def _extract_source_urls(
    soup: BeautifulSoup,
    publication_url: str,
    source_profile_url: str,
) -> list[str]:
    urls: list[str] = []
    seen: set[str] = set()

    def add_url(value: str | None) -> None:
        if not value:
            return
        absolute = urljoin(publication_url, value)
        if absolute in seen:
            return
        seen.add(absolute)
        urls.append(absolute)

    add_url(publication_url)
    add_url(source_profile_url)

    for meta_name in [
        "citation_pdf_url",
        "citation_fulltext_html_url",
        "citation_abstract_html_url",
        "citation_public_url",
        "citation_doi",
    ]:
        for value in _extract_meta_values(soup, [meta_name]):
            if meta_name == "citation_doi" and not value.lower().startswith("http"):
                value = f"https://doi.org/{value}"
            add_url(value)

    return urls


def _normalize_name(value: str) -> str:
    ascii_value = normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    lowered = ascii_value.lower().strip()
    return re.sub(r"\s+", " ", lowered)


def _extract_author_positions(
    author_list: Iterable[str],
    group_members: Iterable[str],
) -> list[dict[str, str | int]]:
    normalized_group_members = [_normalize_name(name) for name in group_members if _clean_text(name)]
    author_positions: list[dict[str, str | int]] = []
    authors = list(author_list)

    if not authors or not normalized_group_members:
        return author_positions

    for index, author in enumerate(authors):
        normalized_author = _normalize_name(author)
        if not any(
            member == normalized_author
            or member in normalized_author
            or normalized_author in member
            for member in normalized_group_members
        ):
            continue

        if len(authors) == 1:
            position = "first"
        elif index == 0:
            position = "first"
        elif index == len(authors) - 1:
            position = "last"
        else:
            position = "middle"

        author_positions.append({
            "name": author,
            "position": position,
            "index": index,
        })

    return author_positions


def _extract_publication_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    links: list[str] = []
    seen: set[str] = set()

    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if not re.search(r"/en/publications/[^/?#]+", href):
            continue
        absolute = urljoin(base_url, href)
        if absolute in seen:
            continue
        seen.add(absolute)
        links.append(absolute)

    return links


def _extract_next_listing_url(html: str, base_url: str) -> str | None:
    soup = BeautifulSoup(html, "lxml")

    next_candidates = []
    rel_next = soup.find("a", attrs={"rel": re.compile(r"\bnext\b", re.I)})
    if rel_next and rel_next.get("href"):
        next_candidates.append(rel_next["href"])

    for anchor in soup.find_all("a", href=True):
        text = anchor.get_text(" ", strip=True).lower()
        aria = (anchor.get("aria-label") or "").lower()
        if "next" in text or "next" in aria:
            next_candidates.append(anchor["href"])

    for candidate in next_candidates:
        absolute = urljoin(base_url, candidate)
        if absolute != base_url:
            return absolute

    return None


def _detail_record_from_html(
    html: str,
    author: str,
    source_profile_url: str,
    publication_url: str,
    group_member_names: Iterable[str] | None = None,
) -> PublicationRecord | None:
    soup = BeautifulSoup(html, "lxml")
    title = _extract_title(soup)
    if not title:
        return None

    author_list = _extract_author_list(soup)

    return PublicationRecord(
        author=author,
        title=title,
        abstract=_extract_abstract(soup),
        keywords=_extract_keywords(soup),
        publication_url=publication_url,
        source_profile_url=source_profile_url,
        publication_year=_extract_publication_year(soup),
        author_list=author_list,
        group_author_positions=_extract_author_positions(author_list, group_member_names or [author]),
        source_urls=_extract_source_urls(soup, publication_url, source_profile_url),
    )


def scrape_publications_for_staff(
    client: HttpClient,
    staff_name: str,
    profile_url: str,
    max_pages: int = 25,
    max_publications: int | None = None,
    group_member_names: Iterable[str] | None = None,
) -> list[PublicationRecord]:
    """Scrape publication metadata for one staff member.

    The scraper first tries the profile page and then the staff publications
    listing page. It follows next links when available and extracts metadata from
    publication detail pages using citation meta tags and page headings.
    """

    publication_records: list[PublicationRecord] = []
    publication_urls_seen: set[str] = set()

    candidate_urls = [profile_url.rstrip("/"), profile_url.rstrip("/") + "/publications/"]

    for start_url in candidate_urls:
        current_url = start_url
        page_index = 0

        while current_url and page_index < max_pages:
            page_index += 1
            try:
                response = client.get(current_url)
            except Exception as exc:  # noqa: BLE001
                logging.warning("Skipping publication listing for %s at %s: %s", staff_name, current_url, exc)
                break

            listing_links = _extract_publication_links(response.text, current_url)
            if not listing_links and current_url.endswith("/publications/"):
                logging.info("No listing links found for %s on %s", staff_name, current_url)

            for publication_url in listing_links:
                if publication_url in publication_urls_seen:
                    continue
                try:
                    detail_response = client.get(publication_url)
                except Exception as exc:  # noqa: BLE001
                    logging.warning(
                        "Skipping publication detail for %s at %s: %s", staff_name, publication_url, exc
                    )
                    continue

                record = _detail_record_from_html(
                    detail_response.text,
                    staff_name,
                    profile_url,
                    publication_url,
                    group_member_names=group_member_names,
                )
                if record is None:
                    continue

                publication_urls_seen.add(publication_url)
                publication_records.append(record)

                if max_publications is not None and len(publication_records) >= max_publications:
                    return publication_records

            next_url = _extract_next_listing_url(response.text, current_url)
            if not next_url or next_url == current_url:
                break
            current_url = next_url

    return publication_records


def publications_to_json(publications: Iterable[PublicationRecord]) -> list[dict[str, object]]:
    """Convert publication records to JSON-serializable dictionaries."""

    return [asdict(publication) for publication in publications]
