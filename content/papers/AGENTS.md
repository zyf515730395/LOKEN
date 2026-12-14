# Public paper data

- `ledger/` (`state.json` + monthly `shards/*.json`) owns arXiv/HF collection cursors, `hf_daily` enrichment metadata (`ai_summary`, `ai_keywords`, `github_repo`, `github_stars`, `upvotes`, `organization`), `code_url`, and `pending`/`accepted`/`rejected` curation decisions. `published` records the first verified publication date from arXiv or HF (`publishedAt`); `updated` preserves latest collection revision.
- `archive.json` (`version: 2`) is the canonical historical/public arXiv paper archive. Synchronize archive/ledger updates through concurrency-checked atomic transactions (`curation.py` or `unified_daily.py`).
- `summaries/` (`YYYY-MM.json`, `SUMMARY_STORE_VERSION = 1`) stores validated structured Chinese summaries (`one_sentence`, `problem`, `contributions`) for arXiv papers.
- `paper-annotations.json` (`version: 2`) owns validated public `topics`/`tags`/`paper_type`/`institutions` metadata for arXiv papers. Conference IDs never enter this file.
- `conference-papers.json` stores official accepted-paper metadata from proceedings (`proceedings.py`), independent of archive review decisions. Raw downloaded HTML and maintenance reports stay in ignored `build/conferences/`.
- `conference-library.json` stores the public conference overlay: stable DOI/official-URL identities, screened topics, provenance, publication dates, `summary`, and optional `annotation`. Retained `topic_review` all-false tombstones stay hidden with empty topics and cannot be resurrected by intake.
- `paradigm-observations.json` stores curated mechanism-level readings of published weekly analyses, bound to exact trend hashes and supporting paper IDs.
- Private sources, external caches, unified batch packets, receipts, and reports remain under ignored `build/` (`build/paper-summaries/` and `build/conferences/`). Never commit test data, caches, or legacy `docs/` outputs here.
