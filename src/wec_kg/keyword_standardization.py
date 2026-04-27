"""
Keyword Standardization Module for Phase 3

Enriches publication records with standardized keywords through:
1. Cleaning and normalization of author keywords
2. KeyBERT fallback extraction for records with empty keywords
3. Lemmatization via spaCy
4. Corpus-level fuzzy merging to build canonical keyword forms
5. Generic term filtering
"""

import json
import logging
import re
import sys
from collections import defaultdict, Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

try:
    import spacy
except ImportError:
    spacy = None

try:
    from keybert import KeyBERT
except ImportError:
    KeyBERT = None

try:
    from rapidfuzz import fuzz
except ImportError:
    fuzz = None


logger = logging.getLogger(__name__)

_SPACY_MODEL_UNAVAILABLE = False
_KEYBERT_MODEL = None


# Generic terms to filter out from final standardized keyword lists
GENERIC_TERMS = {
    "research", "study", "results", "analysis", "method", "methods", 
    "methodology", "data", "model", "models", "approach", "approaches",
    "process", "processes", "technique", "techniques", "finding", "findings",
    "work", "work", "paper", "article", "publication", "research article",
    "abstract", "introduction", "conclusion", "discussion", "background",
    "objective", "objectives", "aim", "aims", "question", "questions",
    "hypothesis", "hypotheses", "theory", "theories", "concept", "concepts",
    "framework", "frameworks", "system", "systems", "case", "cases",
    "example", "examples", "application", "applications", "use", "uses",
    "review", "reviews", "overview", "analysis", "investigation", 
    "investigation", "observation", "observations", "experiment", "experiments",
    "test", "tests", "assessment", "evaluation", "measurement", "measurement",
    "understanding", "knowledge", "insight", "insights", "perspective", 
    "perspectives", "view", "views", "aspect", "aspects", "feature", "features",
    "characteristic", "characteristics", "property", "properties", "behavior",
    "behaviours", "pattern", "patterns", "trend", "trends", "change", "changes",
    "development", "developments", "evolution", "effect", "effects", "impact",
    "impacts", "issue", "issues", "problem", "problems", "solution", "solutions",
    "challenge", "challenges", "opportunity", "opportunities", "improvement",
    "improvements", "progress", "performance", "output", "outcomes", "outcome",
    "result", "conclusion", "implications", "application",
    "et al", "et", "al"  # Common citation artifacts
}

BOILERPLATE_PHRASES = {
    "wur publication",
    "wageningen university",
    "wageningen university & research",
    "pure research",
    "research output",
    "publication metadata",
    "author keywords"
}


DEFAULT_CUSTOM_STOPWORDS = {
    # Portal meta noise
    "publisher", "published", "volume", "issue", "pages", "doi", "issn",
    "license", "rights", "copyright", "wageningen", "university", "research",
    # Generic research terms
    "background", "methods", "results", "conclusions", "study", "paper",
    "article", "author", "abstract",
}

ALLOWED_KEYWORD_POS = {"NOUN", "PROPN"}


@dataclass
class StandardizationMetrics:
    """Track Phase 3 processing statistics."""
    papers_processed: int = 0
    papers_needing_fallback: int = 0
    total_extracted_terms: int = 0
    total_original_terms: int = 0
    total_merged_terms: int = 0
    total_removed_generic: int = 0
    errors: List[str] = field(default_factory=list)


def _normalize_stopwords(custom_stopwords: Optional[Set[str]] = None) -> Set[str]:
    stopwords = {word.strip().lower() for word in DEFAULT_CUSTOM_STOPWORDS}
    if custom_stopwords:
        stopwords.update(word.strip().lower() for word in custom_stopwords if word and word.strip())
    return stopwords


def _is_valid_keyword_candidate(keyword: str) -> bool:
    if len(keyword) < 3:
        return False
    if re.search(r"\d", keyword):
        return False
    return True


def _clean_keyword(keyword: str, custom_stopwords: Optional[Set[str]] = None) -> str:
    """
    Clean a single keyword string: lowercase, strip punctuation, normalize whitespace.
    
    Args:
        keyword: Raw keyword string
        
    Returns:
        Cleaned keyword string (may be empty if boilerplate)
    """
    stopwords = _normalize_stopwords(custom_stopwords)

    # Strip whitespace and lowercase
    cleaned = keyword.strip().lower()
    
    # Remove punctuation except hyphens within words
    cleaned = re.sub(r"[^\w\s-]", " ", cleaned)
    
    # Normalize internal whitespace
    cleaned = re.sub(r"\s+", " ", cleaned).strip()

    if not cleaned:
        return ""

    filtered_tokens = [token for token in cleaned.split() if token not in stopwords]
    cleaned = " ".join(filtered_tokens).strip()

    if not cleaned:
        return ""
    
    # Filter boilerplate phrases
    if cleaned in BOILERPLATE_PHRASES:
        return ""

    if not _is_valid_keyword_candidate(cleaned):
        return ""
    
    return cleaned


def clean_keywords(keywords: List[str], custom_stopwords: Optional[Set[str]] = None) -> List[str]:
    """
    Clean and deduplicate a list of keywords.
    
    Args:
        keywords: List of raw keyword strings
        
    Returns:
        List of cleaned, non-empty, deduplicated keywords
    """
    cleaned = set()
    for kw in keywords:
        clean = _clean_keyword(kw, custom_stopwords)
        if clean:  # Only add non-empty results
            cleaned.add(clean)
    return sorted(list(cleaned))


def _extract_keybert_keywords(
    title: str,
    abstract: str,
    model: Optional["KeyBERT"] = None,
    top_n: int = 10,
    custom_stopwords: Optional[Set[str]] = None,
) -> List[str]:
    """
    Extract keywords from title+abstract using KeyBERT.
    
    Args:
        title: Publication title
        abstract: Publication abstract
        model: KeyBERT model instance (will initialize if None)
        top_n: Number of top keywords to extract
        
    Returns:
        List of extracted keywords (cleaned)
    """
    if not title or not abstract:
        return []
    
    if KeyBERT is None:
        logger.warning("KeyBERT not installed; skipping fallback extraction")
        return []
    
    try:
        global _KEYBERT_MODEL
        if model is None:
            # Lazy initialization with one shared model instance per process.
            if _KEYBERT_MODEL is None:
                _KEYBERT_MODEL = KeyBERT(model="all-MiniLM-L6-v2")
            model = _KEYBERT_MODEL
        
        # Combine title and abstract for extraction
        text = f"{title}. {abstract}"
        
        # Extract keywords; KeyBERT returns list of (keyword, score) tuples
        keywords = model.extract_keywords(
            text,
            top_n=top_n,
            stop_words="english",
            use_mmr=True,
            diversity=0.7,
            nr_candidates=20,
        )
        
        # Extract keyword strings and clean them
        extracted = [kw[0] for kw in keywords if kw[0]]
        return clean_keywords(extracted, custom_stopwords)
    except Exception as e:
        logger.error(f"KeyBERT extraction failed: {e}")
        return []


def _lemmatize_keywords(
    keywords: List[str],
    nlp=None,
    custom_stopwords: Optional[Set[str]] = None,
) -> List[str]:
    """
    Lemmatize keywords using spaCy.
    
    Args:
        keywords: List of keywords to lemmatize
        nlp: spaCy model instance (will initialize if None)
        
    Returns:
        List of lemmatized keywords
    """
    if spacy is None:
        logger.warning("spaCy not installed; skipping lemmatization")
        return keywords

    global _SPACY_MODEL_UNAVAILABLE
    if _SPACY_MODEL_UNAVAILABLE:
        return keywords
    
    try:
        if nlp is None:
            # Load model; auto-download if missing
            try:
                nlp = spacy.load("en_core_web_md")
            except OSError:
                logger.info("Downloading spacy model en_core_web_md...")
                import subprocess
                subprocess.run(
                    [sys.executable, "-m", "spacy", "download", "en_core_web_md"],
                    check=True
                )
                nlp = spacy.load("en_core_web_md")
        
        lemmatized = []
        stopwords = _normalize_stopwords(custom_stopwords)
        for kw in keywords:
            doc = nlp(kw)
            lemmas = []
            for token in doc:
                if token.is_space or token.is_punct or token.is_stop:
                    continue
                if token.pos_ not in ALLOWED_KEYWORD_POS:
                    continue
                lemma = token.lemma_.strip().lower()
                if not lemma or lemma in stopwords:
                    continue
                lemmas.append(lemma)
            if lemmas:
                lemma_str = " ".join(lemmas)
                if lemma_str and _is_valid_keyword_candidate(lemma_str):
                    lemmatized.append(lemma_str)
        
        return sorted(list(set(lemmatized)))  # Deduplicate
    except Exception as e:
        logger.error(f"spaCy lemmatization failed: {e}")
        _SPACY_MODEL_UNAVAILABLE = True
        return keywords


def _remove_generic_terms(keywords: List[str]) -> List[str]:
    """
    Remove generic research keywords from the list.
    
    Args:
        keywords: List of keywords to filter
        
    Returns:
        List with generic terms removed
    """
    filtered = []
    for kw in keywords:
        # Check if keyword is entirely generic
        if kw not in GENERIC_TERMS and kw not in GENERIC_TERMS:
            # Also check if multiple words, none should be exclusively generic patterns
            words = kw.split()
            if not all(word in GENERIC_TERMS for word in words):
                filtered.append(kw)
    return filtered


def standardize_keywords_single(
    keywords: List[str],
    title: str = "",
    abstract: str = "",
    keybert_model=None,
    spacy_model=None,
    fallback_on_empty: bool = True,
    custom_stopwords: Optional[Set[str]] = None,
) -> Tuple[List[str], Dict[str, Any]]:
    """
    Standardize keywords for a single publication.
    
    Args:
        keywords: Original keywords list (may be empty)
        title: Publication title for fallback extraction
        abstract: Publication abstract for fallback extraction
        keybert_model: KeyBERT instance (optional)
        spacy_model: spaCy model instance (optional)
        fallback_on_empty: If True, use KeyBERT to extract keywords when empty
        
    Returns:
        Tuple of (standardized_keywords, metadata_dict)
        metadata_dict includes: used_fallback, original_count, final_count
    """
    metadata = {
        "used_fallback": False,
        "original_count": len(keywords),
        "final_count": 0
    }
    
    # Step 1: Clean original keywords
    cleaned = clean_keywords(keywords, custom_stopwords) if keywords else []
    
    # Step 2: Fallback extraction if empty and requested
    if not cleaned and fallback_on_empty and (title or abstract):
        cleaned = _extract_keybert_keywords(
            title,
            abstract,
            keybert_model,
            top_n=10,
            custom_stopwords=custom_stopwords,
        )
        metadata["used_fallback"] = True
    
    # Step 3: Lemmatization
    lemmatized = _lemmatize_keywords(cleaned, spacy_model, custom_stopwords)
    
    # Step 4: Remove generic terms
    final = _remove_generic_terms(lemmatized)
    
    metadata["final_count"] = len(final)
    return sorted(list(set(final))), metadata


def build_global_keyword_canonicals(
    publications: List[Dict],
    similarity_threshold: float = 0.90
) -> Dict[str, str]:
    """
    Build a global canonical mapping for keywords across the corpus using fuzzy matching.
    
    Args:
        publications: List of publication records with 'standardized_keywords' field
        similarity_threshold: RapidFuzz similarity threshold for merging (0-1)
        
    Returns:
        Dict mapping variant forms to canonical forms
    """
    if fuzz is None:
        logger.warning("RapidFuzz not installed; skipping fuzzy merge")
        return {}
    
    # Collect all unique keywords and count frequencies
    keyword_freq = Counter()
    for pub in publications:
        keywords = pub.get("standardized_keywords", [])
        for kw in keywords:
            keyword_freq[kw] += 1
    
    if not keyword_freq:
        return {}
    
    # Sort by frequency (descending) for canonical preference
    sorted_keywords = sorted(keyword_freq.items(), key=lambda x: -x[1])
    
    # Build canonical mapping via fuzzy matching
    canonicals = {}  # variant -> canonical
    canonical_keywords = set()
    
    for keyword, freq in sorted_keywords:
        if keyword in canonicals:
            # Already mapped to a canonical
            continue
        
        # This keyword becomes canonical for its cluster
        canonical = keyword
        canonical_keywords.add(canonical)
        canonicals[keyword] = canonical
        
        # Find and map similar keywords to this canonical
        for other_keyword, other_freq in sorted_keywords:
            if other_keyword in canonical_keywords or other_keyword in canonicals:
                continue
            
            similarity = fuzz.token_set_ratio(keyword, other_keyword) / 100.0
            if similarity >= similarity_threshold:
                canonicals[other_keyword] = canonical
    
    return canonicals


def apply_canonicals_to_keywords(
    keywords: List[str],
    canonical_map: Dict[str, str]
) -> List[str]:
    """
    Apply canonical mapping to a keyword list.
    
    Args:
        keywords: Original keywords
        canonical_map: Dict from variant to canonical form
        
    Returns:
        List of canonical keywords (deduplicated)
    """
    canonical_keywords = set()
    for kw in keywords:
        canonical = canonical_map.get(kw, kw)
        canonical_keywords.add(canonical)
    return sorted(list(canonical_keywords))


def standardize_publications(
    publications: List[Dict],
    keybert_model=None,
    spacy_model=None,
    similarity_threshold: float = 0.90,
    fallback_on_empty: bool = True,
    custom_stopwords: Optional[Set[str]] = None,
) -> Tuple[List[Dict], StandardizationMetrics]:
    """
    Standardize keywords across all publications.
    
    Full pipeline:
    1. Standardize each publication's keywords individually
    2. Build global keyword canonicals via fuzzy matching
    3. Re-apply canonicals to ensure cluster coherence
    4. Generate metrics report
    
    Args:
        publications: List of publication records
        keybert_model: KeyBERT instance (optional; will initialize on first use)
        spacy_model: spaCy model instance (optional; will initialize on first use)
        similarity_threshold: RapidFuzz similarity threshold
        fallback_on_empty: Use KeyBERT fallback when keywords are empty
        
    Returns:
        Tuple of (enriched_publications, metrics)
    """
    metrics = StandardizationMetrics()
    enriched = []
    
    # Step 1: Per-publication standardization
    logger.info(f"Standardizing {len(publications)} publications...")
    for i, pub in enumerate(publications):
        try:
            keywords = pub.get("keywords", [])
            title = pub.get("title", "")
            abstract = pub.get("abstract", "")
            
            standardized, meta = standardize_keywords_single(
                keywords,
                title,
                abstract,
                keybert_model,
                spacy_model,
                fallback_on_empty,
                custom_stopwords,
            )
            
            # Add standardized keywords to publication
            pub_enriched = pub.copy()
            pub_enriched["standardized_keywords"] = standardized
            pub_enriched["_standardization_meta"] = meta
            
            enriched.append(pub_enriched)
            
            metrics.papers_processed += 1
            if meta["used_fallback"]:
                metrics.papers_needing_fallback += 1
            metrics.total_original_terms += meta["original_count"]
            metrics.total_extracted_terms += meta["final_count"]
            
            if (i + 1) % 10 == 0:
                logger.info(f"  Processed {i+1}/{len(publications)} publications")
        except Exception as e:
            logger.error(f"Error processing publication {i}: {e}")
            metrics.errors.append(f"Publication {i}: {str(e)}")
            enriched.append(pub)  # Preserve original if error
    
    # Step 2: Build global canonicals
    logger.info("Building global keyword canonicals via fuzzy matching...")
    canonical_map = build_global_keyword_canonicals(enriched, similarity_threshold)
    metrics.total_merged_terms = len(canonical_map)
    
    # Step 3: Re-apply canonicals for coherence
    logger.info("Applying canonical mapping to all publications...")
    for pub in enriched:
        original = pub.get("standardized_keywords", [])
        canonical = apply_canonicals_to_keywords(original, canonical_map)
        
        # Final generic term removal (second pass with full context)
        final = _remove_generic_terms(canonical)
        
        pub["standardized_keywords"] = final
        metrics.total_removed_generic += len(canonical) - len(final)
    
    logger.info(f"Standardization complete: {metrics.papers_processed} papers, "
                f"{metrics.papers_needing_fallback} using fallback extraction")
    
    return enriched, metrics


def standardize_publications_from_file(
    input_path: Path,
    output_path: Path = None,
    backup_path: Path = None,
    keybert_model=None,
    spacy_model=None,
    similarity_threshold: float = 0.90,
    fallback_on_empty: bool = True,
    custom_stopwords: Optional[Set[str]] = None,
) -> StandardizationMetrics:
    """
    Load publications from JSON, standardize keywords, and write back.
    
    Args:
        input_path: Path to input publications_data.json
        output_path: Path to output (defaults to input_path if not provided)
        backup_path: Path to write backup before overwriting (e.g., publications_data.pre_phase3.json)
        keybert_model: KeyBERT instance (optional)
        spacy_model: spaCy model instance (optional)
        similarity_threshold: RapidFuzz similarity
        fallback_on_empty: Use KeyBERT fallback
        
    Returns:
        StandardizationMetrics with processing report
    """
    input_path = Path(input_path)
    output_path = Path(output_path) if output_path else input_path
    
    # Read input
    logger.info(f"Reading publications from {input_path}")
    with open(input_path, "r", encoding="utf-8") as f:
        publications = json.load(f)
    
    # Write backup if requested
    if backup_path:
        backup_path = Path(backup_path)
        logger.info(f"Writing backup to {backup_path}")
        with open(backup_path, "w", encoding="utf-8") as f:
            json.dump(publications, f, indent=2)
    
    # Standardize
    enriched, metrics = standardize_publications(
        publications,
        keybert_model,
        spacy_model,
        similarity_threshold,
        fallback_on_empty,
        custom_stopwords,
    )
    
    # Write output
    logger.info(f"Writing enriched publications to {output_path}")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2)
    
    # Clean up metadata from output (no need to persist internal tracking)
    for pub in enriched:
        pub.pop("_standardization_meta", None)
    
    # Re-write cleaned output
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(enriched, f, indent=2)
    
    return metrics
