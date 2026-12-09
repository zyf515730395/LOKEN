"""Configured research-scope exclusions shared by intake and publication."""
import re

from papers.archive_store import ARCHIVE_SCHEMA_VERSION, build_v2_archive_payload, normalize_archive_dict


def excluded(config, paper_id='', title='', tags=()):
    rules = config.get('publication', {})
    return (
        paper_id in set(rules.get('excluded_paper_ids', []))
        or bool(set(tags) & set(rules.get('excluded_tags', [])))
        or any(
            re.search(pattern, title.replace('-', ' ').replace('_', ' '), re.I)
            for pattern in rules.get('excluded_title_patterns', [])
        )
    )


def filter_archive(archive, ledger, config, annotations=None):
    papers_ledger = ledger.get('papers', {})
    if archive.get('version') == ARCHIVE_SCHEMA_VERSION and isinstance(archive.get('papers'), dict):
        normalized = normalize_archive_dict(archive)
        kept = {
            key: record
            for key, record in normalized.items()
            if not excluded(
                config,
                key,
                record['title'],
                [
                    *papers_ledger.get(key, {}).get('subtopics', []),
                    *getattr((annotations or {}).get(key), 'tags', ()),
                ],
            )
        }
        return build_v2_archive_payload(kept)

    from papers.site import parse_entry

    return {
        topic: {
            key: value
            for key, value in entries.items()
            if not excluded(
                config,
                key,
                parse_entry(key, value)['title'],
                [
                    *papers_ledger.get(key, {}).get('subtopics', []),
                    *getattr((annotations or {}).get(key), 'tags', ()),
                ],
            )
        }
        for topic, entries in archive.items()
        if isinstance(entries, dict)
    }


def excluded_row(config, row):
    identity = re.search(r'arxiv\.org/abs/(\d{4}\.\d{4,5})(?:v\d+)?$', row.get('paper_url', ''))
    return excluded(config, row['id'], row['title'], row.get('tags', ())) or bool(
        identity and excluded(config, identity[1])
    )
