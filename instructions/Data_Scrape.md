# Step 1: Scraping WUR WEC Publications

## Objective
Extract a clean dataset of publications from the WUR Wildlife Ecology and Conservation (WEC) group.

## Requirements
- **Library**: `playwright` (preferred for JS rendering) or `BeautifulSoup4`.
- **Target 1**: `https://www.wur.nl/en/chair-groups/wildlife-ecology-and-conservation/people`
- **Target 2**: `https://research.wur.nl/en/persons/[name]`

## Logic
1. **Staff Extraction**: Scrape the primary WUR page to get a list of all staff names.
2. **Profile Mapping**: Construct the Research@WUR URL. Note: Names often need to be slugified (e.g., "John Doe" -> "john-doe").
3. **Publication Scrape**: For each profile:
    - Navigate to the "Research Output" tab.
    - Extract: `Title`, `Abstract` (if available), and `Author Keywords`.
    - Handle pagination if a researcher has >50 publications.
4. **Rate Limiting**: Implement a 2-5 second delay between requests.

## Output Format
Save to `publications_data.json`:
```json
[
  {
    "author": "Staff Name",
    "title": "Title of Paper",
    "abstract": "...",
    "keywords": ["keyword1", "keyword2"]
  }
]