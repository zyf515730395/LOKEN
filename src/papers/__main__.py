"""Single entry point for collection, review, batches, publication and status."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys

from papers import paths
from papers.model_runtime import DEFAULT_MODEL, DEFAULT_MODEL_TIMEOUT_SECONDS, DEFAULT_MODEL_WORKERS, MAX_MODEL_WORKERS


def _node_arg(node: str, target: Path) -> str:
    if sys.platform == 'linux' and Path(node).name.lower().endswith('.exe'):
        import subprocess
        return subprocess.check_output(['wslpath', '-w', str(target)], text=True).strip()
    return str(target)


def build(out_dir=None):
    import shutil
    import subprocess
    from papers.web_export import export_web
    target = Path(out_dir) if out_dir and os.path.isabs(str(out_dir)) else paths.ROOT / (out_dir or 'dist')
    export_result = export_web(target)
    node = shutil.which('node') or shutil.which('node.exe')
    if node is None:
        raise RuntimeError('Node.js is required to build static web pages')
    subprocess.run(
        [node, _node_arg(node, paths.ROOT / 'web' / 'build.mjs'), '--out', _node_arg(node, target)],
        cwd=paths.ROOT,
        check=True,
    )
    return export_result


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['collect', 'curate', 'build', 'export-web', 'status', 'daily'])
    parser.add_argument('--out', default='dist', help='output directory for export-web / build')
    parser.add_argument('--model', default=os.environ.get('TOGOS_WSL_LLM_MODEL', DEFAULT_MODEL))
    parser.add_argument('--base-url', default=os.environ.get('TOGOS_WSL_LLM_BASE_URL', 'http://127.0.0.1:8000/v1'))
    parser.add_argument('--timeout', type=float, default=DEFAULT_MODEL_TIMEOUT_SECONDS)
    parser.add_argument('--workers', type=int, default=DEFAULT_MODEL_WORKERS)
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument('--limit', type=int, default=100)
    scope.add_argument('--all', action='store_true', help='attempt every queued paper once')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if args.limit < 1 or not 1 <= args.workers <= MAX_MODEL_WORKERS or args.timeout <= 0:
        parser.error(f'limit/timeout must be positive; workers must be 1-{MAX_MODEL_WORKERS}')
    if args.all:
        args.limit = None
    if args.command == 'collect':
        from papers.collector import collect
        print(json.dumps(collect(paths.CONFIG)))
    elif args.command == 'build':
        if not args.dry_run:
            print(json.dumps(build(args.out), ensure_ascii=False))
    elif args.command == 'export-web':
        if not args.dry_run:
            from papers.web_export import export_web
            out_path = paths.ROOT / args.out if not os.path.isabs(args.out) else args.out
            print(json.dumps(export_web(out_path), ensure_ascii=False))
    elif args.command == 'status':
        from papers.summaries.workflow import status_snapshot
        from papers.curation import run
        print(json.dumps({'curation': run(model=args.model, base_url=args.base_url, dry_run=True),
                          'summaries': status_snapshot()}, ensure_ascii=False))
    else:
        from papers.curation import run
        result = run(model=args.model, base_url=args.base_url, timeout=args.timeout, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False))
        partial = bool(result.get('failures'))
        if args.command == 'daily' and not args.dry_run:
            from papers.summaries.workflow import run_summaries
            from papers.annotations.workflow import run_annotations
            summary = run_summaries(model=args.model, base_url=args.base_url, timeout=args.timeout,
                                    workers=args.workers, limit=args.limit)
            annotation = run_annotations(model=args.model, base_url=args.base_url, timeout=args.timeout,
                                         workers=args.workers, limit=args.limit)
            print(f'summaries={summary.succeeded}/{summary.selected} annotations={annotation.succeeded}/{annotation.selected}')
            partial = partial or bool(summary.failed or annotation.failed)
        if not args.dry_run:
            build()
        return 3 if partial else 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
