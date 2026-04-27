# Step 2: NLP and Keyword Standardization

## Objective
Convert raw titles and abstracts into a clean, standardized list of "Topics" (Nodes).

## Requirements
- **Libraries**: `spacy` (en_core_web_md), `KeyBERT`.
- **Model**: `all-MiniLM-L6-v2` via KeyBERT for efficiency.

## Logic
1. **Cleaning**: Remove stop words, punctuation, and WUR-specific boilerplate.
2. **Extraction**: For papers missing "Author Keywords," use KeyBERT on `Title + Abstract` to extract the top 10 keywords.
3. **Standardization**:
    - Convert all to lowercase.
    - Lemmatize (e.g., "Forests" -> "forest").
    - **Fuzzy Matching**: Use `RapidFuzz` or `Levenshtein` distance to group similar terms. If two terms have a similarity >90%, merge them into the more frequent version.
4. **Filtering**: Remove extremely generic terms (e.g., "research," "study," "results").

## Output
Update `publications_data.json` to include a `standardized_keywords` field.