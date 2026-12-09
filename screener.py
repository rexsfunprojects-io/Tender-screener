"""
tender-screener
---------------
Searches CanadaBuys for open Alberta hauling/hired-equipment tenders,
filters out false positives, and saves a clean list to results.csv.
"""

import csv
import os
import re
import time
from datetime import date
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

# ── Configuration — edit these lists to change what the screener looks for ───

BASE_URL = "https://canadabuys.canada.ca"
SEARCH_PATH = "/en/tender-opportunities"
OUTPUT_FILE = "results.csv"
SLEEP_SECONDS = 2  # pause between requests to be polite to the server

# One search request is sent for each keyword in this list.
KEYWORDS = [
    "hauling",
    "haul",
    "trucking",
    "towing",
    "tow truck",
    "lowbed",
    "low bed",
    "hired equipment",
    "equipment rental",
    "equipment and operator",
    "operated equipment",
    "hourly work",
    "gravel",
    "mobile equipment",
]

# Titles that contain any of these words are dropped, even if a keyword matched.
EXCLUDE_WORDS = [
    "bridge",
    "culvert",
    "consulting",
    "study",
    "design services",
]

# After filtering, the script warns if any of these phrases are absent from
# the results — a quick check that the filter isn't accidentally too strict.
SANITY_CHECK_TITLES = [
    "Hired Equipment Services",
    "Hourly Work List",
]

# Set CONTACT_EMAIL in your shell so the server knows who to contact if needed:
#   export CONTACT_EMAIL="you@example.com"
# To make it permanent on a Mac, add that line to ~/.zprofile and re-open Terminal.
_contact = os.environ.get("CONTACT_EMAIL")
HEADERS = {
    "User-Agent": (
        f"Mozilla/5.0 (compatible; tender-screener/1.0; {_contact})"
        if _contact
        else "Mozilla/5.0 (compatible; tender-screener/1.0)"
    )
}

# ── Functions ─────────────────────────────────────────────────────────────────


def build_url(keyword):
    """Return the CanadaBuys search URL for a single keyword.

    The status and location codes are fixed:
      status[87]=87   → Open notices only
      location[1459]=1459 → Alberta only
    """
    return (
        f"{BASE_URL}{SEARCH_PATH}"
        f"?words={quote(keyword, safe='')}"
        f"&status%5B87%5D=87"
        f"&location%5B1459%5D=1459"
        f"&record_per_page=200"
    )


def fetch_page(url):
    """Download the page at url and return its HTML text.

    Sleeps SLEEP_SECONDS before the request so we don't hammer the server.
    Prints a warning if the results table is 200 rows — the maximum the site
    returns — because that means some matching tenders may be cut off.
    """
    time.sleep(SLEEP_SECONDS)
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    html = response.text

    soup = BeautifulSoup(html, "html.parser")
    tbody = soup.find("tbody")
    if tbody:
        row_count = len(tbody.find_all("tr"))
        if row_count >= 200:
            print(
                f"  WARNING: got {row_count} rows — "
                "results may be cut off for this keyword."
            )

    return html


def matches_keyword(title):
    """Return True if the title contains any KEYWORD as a whole word or phrase.

    Uses a word-boundary regex so 'haul' matches 'haul' but not 'hauling',
    and 'tow truck' matches the phrase but not just 'tow' or 'Town of...'.
    """
    for kw in KEYWORDS:
        pattern = r"\b" + re.escape(kw) + r"\b"
        if re.search(pattern, title, re.IGNORECASE):
            return True
    return False


def should_exclude(title):
    """Return True if the title contains any EXCLUDE_WORDS word or phrase.

    Titles that match are dropped even when a keyword also matched.
    Example: 'gravel' matches, but 'bridge' excludes a gravel-bridge-repair title.
    """
    for word in EXCLUDE_WORDS:
        pattern = r"\b" + re.escape(word) + r"\b"
        if re.search(pattern, title, re.IGNORECASE):
            return True
    return False


def parse_table(html):
    """Read the results table and return a list of row dicts.

    Each dict has these keys:
      title, category, open_date, close_date, organization, link

    Returns an empty list if the page has no results table.
    """
    soup = BeautifulSoup(html, "html.parser")
    tbody = soup.find("tbody")
    if not tbody:
        return []

    rows = []
    for tr in tbody.find_all("tr"):
        cells = tr.find_all("td")
        if len(cells) < 5:
            continue

        title_cell = cells[0]
        link_tag = title_cell.find("a")
        # Prefer the title attribute: the site stores the full un-truncated
        # title there even when the visible link text is cut short with "…".
        title = (
            (link_tag.get("title") or link_tag.get_text(strip=True)) if link_tag
            else title_cell.get_text(strip=True)
        )
        relative_link = link_tag.get("href", "") if link_tag else ""
        full_link = (
            BASE_URL + relative_link
            if relative_link.startswith("/")
            else relative_link
        )

        def extract_date(cell):
            # The site sometimes appends "Amended" inside the date cell.
            # Pull out just the YYYY/MM/DD part.
            text = cell.get_text(strip=True)
            match = re.match(r"\d{4}/\d{2}/\d{2}", text)
            return match.group(0) if match else text

        rows.append({
            "title": title,
            "category": cells[1].get_text(strip=True),
            "open_date": extract_date(cells[2]),
            "close_date": extract_date(cells[3]),
            "organization": cells[4].get_text(strip=True),
            "link": full_link,
        })

    return rows


def deduplicate(rows):
    """Remove duplicate rows that share the same link URL.

    The same tender can appear in results for several keywords.
    We keep only the first occurrence.
    """
    seen = set()
    unique = []
    for row in rows:
        if row["link"] not in seen:
            seen.add(row["link"])
            unique.append(row)
    return unique


def is_still_open(row):
    """Return True if the tender's closing date is today or in the future.

    Drops notices that have already closed.  If the date can't be parsed
    (unexpected format), the row is kept rather than silently dropped.
    """
    try:
        close = date.fromisoformat(row["close_date"].replace("/", "-"))
        return close >= date.today()
    except (ValueError, AttributeError):
        return True


def sanity_check(results):
    """Warn if any expected tender title is missing from the final results.

    If a title phrase from SANITY_CHECK_TITLES isn't found, it probably means
    the keyword or exclude filters are accidentally too strict.
    """
    all_titles = " ".join(r["title"] for r in results)
    for phrase in SANITY_CHECK_TITLES:
        if phrase.lower() not in all_titles.lower():
            print(
                f"  WARNING: expected tender not found — "
                f'"{phrase}" is missing from results. '
                "Filter may be too strict."
            )


def save_csv(results, filename):
    """Write results to a CSV file.

    Each row becomes one line. The first line is a header with column names.
    """
    fieldnames = ["title", "category", "open_date", "close_date", "organization", "link"]
    with open(filename, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(results)
    print(f"\nSaved {len(results)} rows to {filename}")


# ── Main ──────────────────────────────────────────────────────────────────────


def main():
    all_rows = []

    for keyword in KEYWORDS:
        print(f"Searching: {keyword!r}")
        url = build_url(keyword)
        try:
            html = fetch_page(url)
        except requests.exceptions.RequestException as e:
            print(f"  WARNING: request failed for {keyword!r} — {e}. Skipping.")
            continue
        rows = parse_table(html)
        print(f"  → {len(rows)} results")
        all_rows.extend(rows)

    print(f"\nTotal rows (before filtering): {len(all_rows)}")

    filtered = [
        row for row in all_rows
        if matches_keyword(row["title"]) and not should_exclude(row["title"])
    ]

    unique = deduplicate(filtered)
    open_tenders = [row for row in unique if is_still_open(row)]

    print(f"Matching rows (after filtering): {len(filtered)}")
    print(f"Unique tenders (after deduplication): {len(unique)}")
    print(f"Still open (close_date >= today): {len(open_tenders)}")
    for row in open_tenders:
        print(f"  {row['title'][:80]}")

    print("\nRunning sanity check...")
    sanity_check(open_tenders)

    save_csv(open_tenders, OUTPUT_FILE)


if __name__ == "__main__":
    main()
