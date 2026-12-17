# Paper pipeline rules

## LOKEN 2.5 Architecture Summary
- Candidate ledger lives sharded under `content/papers/ledger/` (`state.json` + monthly `shards/*.json`); `content/papers/archive.json` uses v2 structured JSON (`ARCHIVE_SCHEMA_VERSION = 2`); paper summaries live in monthly shards under `content/papers/summaries/` (`SUMMARY_STORE_VERSION = 1`).
- Static pages are no longer tracked in `docs/`. `papers.web_export.export_web` (`python -m papers export-web --out dist`) compiles structured JSON shards and `web/build.mjs` builds the Monochrome Geist UI into `dist/` (or `build/web-verify/` during `runtime.publish()`). GitHub Actions `.github/workflows/deploy-pages.yml` builds and deploys `./dist`.
- Daily processing defaults to **zero local GPU** (`unified_daily.py` + `external_sources.py` + `digest_writer.sync_recent_digests_deterministic`):
  1. Reuse free external evidence from **alphaXiv** (`/overview/{id}.md`, `/abs/{id}` AI Overview), **Hugging Face** (`/api/daily_papers`, `/api/papers/{id}`: `ai_summary`, `ai_keywords`, `githubRepo`, `githubStars`, `upvotes`, `organization`), **arXiv** (`/abs/{id}`, `/html/{id}`), and **OpenAlex** (batch `institutions`).
  2. Prepare compact single-pass 4-in-1 batch packets (`review + Chinese summary + taxonomy tags + paper_type`), then atomically validate and publish with `apply` / `runtime.py --apply`.
  3. Deterministically derive weekly digest `contributions` from published Chinese summaries (`summary-reuse-v1`) with zero redundant per-paper LLM calls.
- Paper digests are weekly only. Do not recreate daily paper editions through export, packet application, legacy inference or history upgrades. The daily collection, curation and per-paper summaries remain active.
- Failure convergence uses `curation.py` (`guided-review-v2` hold/quarantine), `retries.py` (`retry-v2` dormant quarantine), and `conference_retry.py` (versioned conference failure queues).

## Sources, publication and taxonomy

- `config/site.yaml` alone defines topics, descriptions, aliases, tag dimensions, subtopics, and publication exclusions (`excluded_years`, `excluded_paper_ids`, depth exclusions). New labels must not be hard-coded.
- **Scope & exclusions**: Stop tracking depth-estimation-only directions across arXiv, HF, and tracked conferences. Depth merely used as conditioning for a genuinely different research task is not sufficient for exclusion. Super Resolution tracks reference-based SR, single-image SR, and low-light image enhancement (LLIE); merely using SR as a downstream upsampler or improving dark-light detection is excluded.
- **Candidate review & preservation**: New candidates since `collection.review_required_since` require explicit acceptance before public lists/search/counts. Preserve previous review decisions and historical visibility; unknown/uncertain inference never authorizes deletion. When a published conference paper merges into an arXiv archive row, preserve accepted topics, annotations, summary, and conference row aliases; existing conference acceptance takes precedence over fresh HF-only screening.
- **Hugging Face Daily Papers**: Adapter of the cloud collector (`papers.huggingface`), reusing configured topic keyword filters. Merge version-normalized arXiv identities, union HF dates/links, and enrich `ai_summary`, `ai_keywords`, `github_repo`, `github_stars`, `upvotes`, `organization`, and `code_url` without overwriting prior review decisions. Non-arXiv HF records use stable `hf-<24 hex>` keys and `YYMM.DDXXX` display IDs; they stay in the ledger and join public rows via overlay without entering arXiv summary/annotation shards.
- **Publication dates**: Every visible topic requires a verifiable publication month. Candidate ledger `published` prefers arXiv first submission and accepts verified HF publication dates (`publishedAt`); `updated` keeps latest revision and `hf_daily.dates` keeps HF selection dates. Conference papers use arXiv first submission, publisher publication date, or OpenReview `odate`.
- **Technical tags**: Describe methods, representations, conditioning, and controls—not task/application/object types (except configured `subtopic` search markers, which do not consume technical tag limits). Each topic requires at least three nonempty technical dimensions; select only from the union of the paper's accepted-topic allowlists; keep at most 5 technical tags and at most 2 per same-named dimension. Surveys have empty technical tags (configured `subtopic` markers allowed).
- **Topic & table ordering**: Within each monthly table and yearly Surveys tab, papers with a valid HF Daily Papers source link appear first, preserving descending publication date and ID order. Tracked-venue and HF papers enter monthly tables or Surveys; remaining verified papers enter the yearly `Others` table.
- **Institutions**: Populate only from verified primary evidence (OpenAlex `authorships.institutions`, HF `organization`, or HTML byline metadata). Missing institutions display `-`; never guess from author names.

## Archived paradigm research

- The standalone page and catalog export have been retired. Preserve the weekly editorial highlights, `config/paradigm-roadmaps.yaml`, `config/paradigms.yaml`, `paradigms.py` and the trend hashes and supporting IDs in `content/papers/paradigm-observations.json` for future research.

## Runtime, Git safety, and publication

- `ai_daily.py` and `industry.py` validate the public snapshots in `content/ai-daily/` and `content/industry/`. Their original heartbeats each collect once and share `briefings.py` for checkpoints and serial publication under the runtime lock. For a new AI issue, `ai_daily.py` checks the full non-flash source list against the same in-memory AI HOT report before checkpointing. Only the public issue is saved. For industry issues, select up to ten verified stories independently for 影像 (`imaging`) and AIGC (`aigc`) before saving. Reject oversized sections so the chat and the site share identical rankings. The paper job excludes both directories. The static export reads validated local snapshots only.
- `runtime.py` (`bash ops/summary_runtime.sh daily`) uses `daily-request.lock` and `runtime.lock`, validates clean `main`, recovers `pending-runtime-push.json` only if `HEAD` matches, builds to `build/web-verify/` (`shared.publication_scope` + `node --check`), stages only `PUBLIC` (`content/papers/` truth stores), commits, and pushes with bounded timeouts and strict SSH host-key verification. Never delete live lock files or force-push.
- `routine_priority.check` verifies recent routine receipts, independent `build/reports/collection-receipt.json` cloud evidence, pause gates, and pending publication transactions.

## Conference intake, dashboards, and dates

- `proceedings.py` owns config-driven official accepted-list collection since 2024; never infer acceptance from fuzzy title similarity alone.
- `conference_library.py` owns the public overlay (`content/papers/conference-library.json`), preserving `topic_review` tombstones (all-false records stay hidden and cannot be resurrected by intake).
- `conference_intake.py` owns newest-first title screening (`screen --apply`), unified evidence preparation (`prepare_conference_evidence`, preferring alphaXiv/HF when `arxiv_id` is available), and bounded source acquisition (`conference_sources.py` + `conference_evidence.py`).
- `conference_retry.py` owns versioned failure queues (`network`, `material`, `identity`, `adapter`, `annotation`) with 1/3/7-day backoff and host cooldowns; `retry-status` is read-only and `retry-release` requires a verified ID and reason.
- `conference_dashboards.py` + `content/papers/conference-dashboards.yaml` manage edition stats, H-index navigation order (Research.com batch), and sourced award/highlight metadata without fabricating undisclosed counts.
- `conference_dates.py` + `conference_discovery.py` + `conference_fuzzy.py` resolve missing publication dates newest-first (arXiv v1, official/DOI/publisher/OpenReview) while preserving partial precision honestly.
- All temporary tests and verification scripts stay under ignored `build/` and must be deleted after validation.
