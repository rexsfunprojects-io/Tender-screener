# tender-screener

Searches [CanadaBuys](https://canadabuys.canada.ca/en/tender-opportunities) for
**open** tender notices in **Alberta** that match hauling and hired-equipment
keywords, filters out false positives, and saves a clean list to `results.csv`.

---

## Setup (one time)

```bash
python3 -m venv .venv          # create an isolated Python environment
source .venv/bin/activate      # activate it (you'll see (.venv) in your prompt)
pip install -r requirements.txt
```

---

## Run

```bash
source .venv/bin/activate      # if not already active
python3 screener.py
```

The script prints each keyword it searches, then writes `results.csv` when done.
If any expected tender is missing it prints a warning so you can investigate.

---

## Customise

Open `screener.py` and edit the lists near the top:

| List | What it does |
|---|---|
| `KEYWORDS` | Words to search for — one search request per keyword |
| `EXCLUDE_WORDS` | Titles containing these words are dropped even if a keyword matched |

---

## Output columns

`title`, `category`, `open_date`, `close_date`, `organization`, `link`

---

## Notes

- The script waits 2 seconds between requests to be polite to the server.
- If a search returns 200 results (the maximum), it prints a warning: some
  matching tenders may have been cut off.
- Duplicate notices (same link appearing under two keywords) are kept only once.
