"""WSL job owner: model lifecycle, daily priority, batch checkpoints and Git publishing."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import os
import re
from pathlib import Path
import signal
import shutil
import subprocess
import sys
import time
import urllib.request
from zoneinfo import ZoneInfo

from papers import paths
from papers.briefings import BRIEFING_DIRS
from papers.model_runtime import (
    ALLOWED_SERVICES, DEFAULT_MODEL_TIMEOUT_SECONDS, DEFAULT_MODEL_WORKERS,
    DEFAULT_SERVICE, MAX_MODEL_WORKERS, expected_model_for_service,
)

PUBLIC = ('content/papers/archive.json', 'content/papers/ledger/',
          'content/papers/summaries/',
          'content/papers/conference-library.json',
          'content/papers/paper-annotations.json', 'content/papers/digests/')
VERIFY_OUT = paths.ROOT / 'build/web-verify'
PRIVATE = paths.ROOT / 'build/paper-summaries'
ZONE = ZoneInfo('Asia/Shanghai')
GIT_PUSH_TIMEOUT_SECONDS = 5 * 60
GIT_SYNC_TIMEOUT_SECONDS = 120
GIT_PUSH_RETRY_SECONDS = 60
GIT_SSH_COMMAND = 'ssh -o BatchMode=yes -o ConnectTimeout=20 -o ServerAliveInterval=15 -o ServerAliveCountMax=4'
PENDING_PUSH = PRIVATE / 'pending-runtime-push.json'
DAILY_STATE = PRIVATE / 'daily-all-state.json'
CONFERENCE_STATE = PRIVATE / 'conference-backlog-state.json'


class RetryableGitPush(RuntimeError):
    """A transient push failure that must not discard completed publication work."""


def command(*args, capture=False, check=True, timeout=None, env=None):
    if timeout is None:
        return subprocess.run(args, cwd=paths.ROOT, check=check, text=True,
                              stdout=subprocess.PIPE if capture else None, env=env)
    process = subprocess.Popen(args, cwd=paths.ROOT, text=True, env=env,
                               stdout=subprocess.PIPE if capture else None,
                               start_new_session=True)
    try:
        stdout, _ = process.communicate(timeout=timeout)
    except (subprocess.TimeoutExpired, KeyboardInterrupt):
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    result = subprocess.CompletedProcess(args, process.returncode, stdout)
    if check:
        result.check_returncode()
    return result


def git(*args, capture=False):
    network = args[0] in ('pull', 'fetch', 'push', 'ls-remote')
    environment = os.environ.copy()
    environment.setdefault('GIT_SSH_COMMAND', GIT_SSH_COMMAND)
    environment['GIT_TERMINAL_PROMPT'] = '0'
    for attempt in range(3 if network else 1):
        try:
            result = command('git', *args, capture=capture, env=environment,
                             timeout=GIT_SYNC_TIMEOUT_SECONDS if network else None)
            return result.stdout.strip() if capture else ''
        except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
            if not network or attempt == 2:
                raise
            delay = 15 * (attempt + 1)
            print(f'Git {args[0]} failed; retrying in {delay}s (attempt {attempt + 2}/3)', flush=True)
            time.sleep(delay)


def _origin_is_ancestor():
    return command('git', 'merge-base', '--is-ancestor', 'origin/main', 'HEAD',
                   check=False).returncode == 0


def _push_main_once(commit, *, timeout=GIT_PUSH_TIMEOUT_SECONDS):
    environment = os.environ.copy()
    environment.setdefault('GIT_SSH_COMMAND', GIT_SSH_COMMAND)
    process = subprocess.Popen(
        ('git', 'push', 'origin', f'{commit}:refs/heads/main'), cwd=paths.ROOT, env=environment,
        start_new_session=True,
    )
    try:
        return_code = process.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        raise RetryableGitPush(
            f'git push timed out after {timeout:g}s; completed commit retained for retry'
        ) from None
    if return_code:
        raise RetryableGitPush(
            f'git push failed: exit={return_code}; completed commit retained for retry'
        )


def _push_main():
    receipt = json.loads(PENDING_PUSH.read_text(encoding='utf-8'))
    commit = receipt.get('commit')
    base = receipt.get('base')
    if (not commit or not base or git('rev-parse', 'HEAD', capture=True) != commit
            or git('rev-parse', f'{commit}^', capture=True) != base):
        raise RuntimeError('Publication history changed; preserve concurrent task commits for review')
    if VERIFY_OUT.is_dir():
        command(sys.executable, '-m', 'shared.publication_scope', '--root', str(VERIFY_OUT))
    _push_main_once(commit)
    git('fetch', 'origin', 'main')
    if commit != git('rev-parse', 'origin/main', capture=True):
        raise RetryableGitPush('git push was not confirmed by origin/main; completed commit retained for retry')
    PENDING_PUSH.unlink(missing_ok=True)


def clean_pull():
    if git('branch', '--show-current', capture=True) != 'main':
        raise RuntimeError('runtime requires main; integrate the reviewed migration first')
    if git('status', '--porcelain', capture=True):
        raise RuntimeError('worktree is not clean; preserve changes and resolve before retry')
    git('pull', '--ff-only', 'origin', 'main')
    recovered = False
    if git('rev-parse', 'HEAD', capture=True) != git('rev-parse', 'origin/main', capture=True):
        if not _origin_is_ancestor():
            raise RuntimeError('local main and origin/main diverged; preserve both histories for review')
        receipt = json.loads(PENDING_PUSH.read_text(encoding='utf-8')) if PENDING_PUSH.exists() else {}
        if receipt.get('commit') != git('rev-parse', 'HEAD', capture=True):
            raise RuntimeError('Local commits await explicit publication; another maintenance job must not push them')
        print('Recovering this runtime publication from its pending push receipt', flush=True)
        _push_main()
        recovered = True
    git('var', 'GIT_AUTHOR_IDENT', capture=True)
    return recovered


def allowed_path(path):
    if path.startswith('content/papers/ledger/'):
        return path == 'content/papers/ledger/state.json' or bool(
            re.fullmatch(r'content/papers/ledger/shards/(?:\d{4}-\d{2}|legacy)\.json', path))
    if path.startswith('content/papers/summaries/'):
        return bool(re.fullmatch(r'content/papers/summaries/(?:\d{4}-\d{2}|legacy)\.json', path))
    if path.startswith('content/papers/digests/'):
        if path == 'content/papers/digests/official-abstracts.json':
            return True
        return bool(re.fullmatch(r'content/papers/digests/weekly-\d{4}-\d{2}-\d{2}\.json', path))
    return path in PUBLIC


def _verify_web_build():
    if VERIFY_OUT.exists():
        shutil.rmtree(VERIFY_OUT)
    command(sys.executable, '-m', 'papers', 'build', '--out', str(VERIFY_OUT))
    command(sys.executable, '-m', 'shared.publication_scope', '--root', str(VERIFY_OUT))
    node = shutil.which('node') or shutil.which('node.exe')
    if node is None:
        raise RuntimeError('Node.js is required for public JavaScript validation')
    subprocess.run([node, '--input-type=module', '--check'], text=True, check=True,
                   input=(paths.ROOT / 'web/build.mjs').read_text(encoding='utf-8'))
    for path in (VERIFY_OUT / 'assets/js').glob('*.js'):
        subprocess.run([node, '--check'], input=path.read_text(encoding='utf-8'), text=True, check=True)


def publish(mode, *, expected_head, model=None, run_local_digests=False, model_day=None):
    digest_failed = False
    today = datetime.now(ZONE).date()
    briefing_dir = BRIEFING_DIRS.get(mode)
    public = (f'content/{briefing_dir}/{today}.json',) if briefing_dir else PUBLIC
    allowed = public.__contains__ if briefing_dir else allowed_path
    if model_day is not None or mode == "model rankings":
        from milestones.trending import check_day, read
        if mode != "model rankings" or model_day is None:
            raise ValueError("Invalid model publication scope")
        check_day(model_day)
        public = (f"content/milestones/trending/{model_day}.json",)
        read(paths.ROOT / public[0])
        allowed = public.__contains__
    if git('branch', '--show-current', capture=True) != 'main' or git('rev-parse', 'HEAD', capture=True) != expected_head:
        raise RuntimeError('Another task changed the branch or committed during inference; preserve both results for review')
    # No untracked or unrelated file can hitchhike in an automatic commit.
    names = git('diff', '--name-only', capture=True).splitlines()
    staged = git('diff', '--cached', '--name-only', capture=True).splitlines()
    untracked = git('ls-files', '--others', '--exclude-standard', capture=True).splitlines()
    if any(not allowed(name) for name in names + staged + untracked):
        raise RuntimeError('unexpected public changes; preserve worktree for review')
    if run_local_digests and mode == 'daily arxiv':
        from papers.digest_writer import generate_recent
        report = generate_recent(model=model)
        digest_failed = bool(report['failures'])
        print('Digest analysis: ' + json.dumps(report, ensure_ascii=False), flush=True)
    _verify_web_build()
    git('diff', '--check')
    names = git('diff', '--name-only', capture=True).splitlines()
    untracked = git('ls-files', '--others', '--exclude-standard', capture=True).splitlines()
    for name in names + untracked:
        if not allowed(name):
            raise RuntimeError('build touched unrelated output')
        path = paths.ROOT / name
        if path.is_file() and any(value in path.read_text(encoding='utf-8') for value in
                                  ('/mnt/g/share', '/home/zyf', 'G:\\share', 'build/paper-summaries',
                                   'vllm-paper.service', 'sglang-paper.service')):
            raise RuntimeError('public output contains private runtime information')
    git('add', '--', *public)
    git('diff', '--cached', '--check')
    staged = git('diff', '--cached', '--name-only', capture=True).splitlines()
    if any(not allowed(name) for name in staged):
        raise RuntimeError('Unexpected staged changes during publication')
    if not staged:
        print('No public changes', flush=True)
        return digest_failed
    if git('branch', '--show-current', capture=True) != 'main' or git('rev-parse', 'HEAD', capture=True) != expected_head:
        raise RuntimeError('Publication base changed during build; preserve the staged results for review')
    message = f'Publish {mode} for {today}' if briefing_dir else f'Publish {mode} paper results for {today}'
    if model_day:
        message = f"Publish model rankings for {model_day}"
    git('commit', '-m', message)
    from papers.candidate_ledger import atomic_write_json
    commit = git('rev-parse', 'HEAD', capture=True)
    if git('rev-parse', f'{commit}^', capture=True) != expected_head:
        raise RuntimeError('Concurrent commit detected; local results retained without pushing')
    atomic_write_json(PENDING_PUSH, {'commit': commit, 'base': expected_head, 'mode': mode})
    _push_main()
    return digest_failed


@contextmanager
def lock(name, *, blocking=True):
    import fcntl
    PRIVATE.mkdir(parents=True, exist_ok=True)
    if name in {'runtime.lock', 'daily-request.lock'}:
        from shared.inference_runtime import runtime_paths
        key = 'runtime_lock' if name == 'runtime.lock' else 'daily_request_lock'
        path = runtime_paths()[key]
    else:
        path = PRIVATE / name
    with path.open('a+b') as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        except BlockingIOError:
            yield False
            return
        try:
            yield True
        finally:
            fcntl.flock(stream, fcntl.LOCK_UN)


def daily_waiting():
    with lock('daily-request.lock', blocking=False) as available:
        return not available


@contextmanager
def model_service(service):
    started = False
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def registered_model():
        try:
            with opener.open('http://127.0.0.1:8000/v1/models', timeout=5) as response:
                model = json.load(response)['data'][0]['id']
            return model if isinstance(model, str) and model else None
        except (OSError, ValueError, KeyError, IndexError):
            return None

    try:
        model = registered_model()
        if model is None and command('systemctl', 'is-active', '--quiet', service, check=False).returncode:
            command('sudo', '-n', '/usr/bin/systemctl', 'start', service)
            started = True
        deadline = time.monotonic() + DEFAULT_MODEL_TIMEOUT_SECONDS
        while True:
            model = registered_model()
            if model is None:
                if command('systemctl', 'is-failed', '--quiet', service, check=False).returncode == 0:
                    raise RuntimeError('model service failed during startup; inspect its systemd journal')
                if time.monotonic() >= deadline:
                    raise RuntimeError('model readiness timed out') from None
                time.sleep(5)
                continue
            break
        expected_model = os.environ.get('TOGOS_WSL_LLM_MODEL') or expected_model_for_service(service)
        if model != expected_model:
            raise RuntimeError('active model differs from the configured paper model; preserve the existing service and inspect its configuration')
        yield model
    finally:
        if started:
            command('sudo', '-n', '/usr/bin/systemctl', 'stop', service)


def execute_daily(args, model, common, expected_head):
    """Recover publication, then catch up the newest arXiv period before backlog."""
    from papers.scheduler import periods
    while True:
        result = _execute_daily_pass(args, model, common, expected_head)
        state = json.loads(DAILY_STATE.read_text())
        saved_period = state.get('arxiv_period', state['started_at'][:10])
        if saved_period >= periods(datetime.now(ZONE))['daily']:
            return result
        expected_head = git('rev-parse', 'HEAD', capture=True)


def _execute_daily_pass(args, model, common, expected_head):
    """Publish arXiv before conferences; retain stage progress across interruption."""
    from papers.candidate_ledger import atomic_write_json
    from papers.conference_intake import PRIVATE as CONFERENCE_PRIVATE, summarize
    state = json.loads(DAILY_STATE.read_text()) if DAILY_STATE.exists() else {}
    if state and state.get('phase') not in {'arxiv', 'arxiv_publish', 'conference', 'conference_publish', 'complete'}:
        raise RuntimeError('invalid daily stage checkpoint; preserve it for inspection')
    from papers.scheduler import periods
    period = periods(datetime.now(ZONE))['daily']
    if (state.get('phase') == 'conference'
            and state.get('arxiv_period', state['started_at'][:10]) < period):
        # Old conference work must not suppress a newer daily arXiv pass.
        atomic_write_json(CONFERENCE_STATE, state)
        history = PRIVATE / 'daily-runs' / (state['started_at'].replace(':', '-') + '-deferred.json')
        atomic_write_json(history, {**state, 'status': 'deferred'})
        state = {}
    if not state or state.get('phase') == 'complete':
        state = {'started_at': datetime.now(ZONE).isoformat(), 'phase': 'arxiv',
                 'limit': args.limit, 'arxiv_exit': 0, 'arxiv_period': period}
        atomic_write_json(DAILY_STATE, state)
    if state['limit'] != args.limit:
        raise RuntimeError('resume daily with its original limit; preserve the active checkpoint')
    if state['phase'] == 'arxiv':
        scope = ['--all'] if args.limit is None else ['--limit', str(args.limit)]
        result = command(sys.executable, '-m', 'papers', 'daily', *common, *scope, check=False)
        if result.returncode not in (0, 3):
            raise RuntimeError(f'daily arxiv failed: exit={result.returncode}; preserve checkpoint')
        state.update(phase='arxiv_publish', arxiv_exit=result.returncode)
        atomic_write_json(DAILY_STATE, state)
    if state['phase'] == 'arxiv_publish':
        digest_failed = publish('daily arxiv', expected_head=expected_head, model=model)
        if digest_failed:
            state.update(arxiv_exit=3, digest_failed=True, digest_report='build/reports/digests/latest.json')
        expected_head = git('rev-parse', 'HEAD', capture=True)
        baseline_path = CONFERENCE_PRIVATE / 'summary-state.json'
        baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
        backlog = json.loads(CONFERENCE_STATE.read_text()) if CONFERENCE_STATE.exists() else {}
        state.update(phase='conference', arxiv_sha=expected_head,
                     conference_baseline=backlog.get('conference_baseline',
                         {k: v.get('attempts', 0) for k, v in baseline.items()}))
        atomic_write_json(DAILY_STATE, state)
        print(f'arXiv stage published: {expected_head}; starting conference queue', flush=True)
    if state['phase'] == 'conference':
        if state.get('arxiv_period', state['started_at'][:10]) < periods(datetime.now(ZONE))['daily']:
            # The arXiv stage or its recovered publication crossed a daily boundary.
            # Hand back to execute_daily before admitting any old conference work.
            return 4
        if datetime.now(ZONE).weekday() >= 5:
            atomic_write_json(CONFERENCE_STATE, state)
            state.update(phase='complete', conference_deferred='weekend',
                         completed_at=datetime.now(ZONE).isoformat())
            atomic_write_json(DAILY_STATE, state)
            archive = PRIVATE / 'daily-runs' / (state['started_at'].replace(':', '-') + '.json')
            atomic_write_json(archive, state)
            return 3 if state['arxiv_exit'] else 0
        baseline = state['conference_baseline']
        receipts_path = CONFERENCE_PRIVATE / 'summary-state.json'
        receipts = json.loads(receipts_path.read_text()) if receipts_path.exists() else {}
        from papers.conference_retry import current_attempt
        from papers.conference_library import load_library
        records = load_library()['papers']
        excluded = {k for k, v in receipts.items() if v.get('attempts', 0) > baseline.get(k, 0)
                    and current_attempt(records.get(k, {}), v)}
        remaining_limit = None if args.limit is None else max(0, args.limit - len(excluded))
        from datetime import timedelta
        now = datetime.now(ZONE)
        saved_period = state.get('arxiv_period', state['started_at'][:10])
        next_daily = datetime.fromisoformat(saved_period).replace(
            hour=18, tzinfo=ZONE) + timedelta(days=1)
        seconds = min(120 * 60, (next_daily - now).total_seconds())
        if seconds <= 0:
            return 4
        report = summarize(limit=remaining_limit, timeout=args.timeout, model=model,
                           runtime_owned=True, excluded_ids=excluded,
                           deadline=time.monotonic() + seconds)
        receipts = json.loads(receipts_path.read_text()) if receipts_path.exists() else {}
        attempted = {k: v for k, v in receipts.items() if v.get('attempts', 0) > baseline.get(k, 0)}
        # Include failures from an interrupted portion, not just the latest process.
        failed = sum(v.get('status') == 'failed' for v in attempted.values())
        state.update(phase='conference_publish', conference_report=report,
                     conference_attempts=list(attempted), conference_failed=failed)
        atomic_write_json(DAILY_STATE, state)
    publish('daily conferences', expected_head=expected_head)
    counts = state.get('conference_report', {}).get('counts', {})
    if counts.get('yielded_to_calendar') or counts.get('yielded_to_deadline'):
        state.update(phase='conference',
                     conference_deferred='weekend' if counts.get('yielded_to_calendar') else 'time_slice',
                     conference_sha=git('rev-parse', 'HEAD', capture=True))
        atomic_write_json(DAILY_STATE, state)
        atomic_write_json(CONFERENCE_STATE, state)
        return 4
    state.update(phase='complete', conference_sha=git('rev-parse', 'HEAD', capture=True),
                 completed_at=datetime.now(ZONE).isoformat())
    atomic_write_json(DAILY_STATE, state)
    CONFERENCE_STATE.unlink(missing_ok=True)
    archive_path = PRIVATE / 'daily-runs' / (state['started_at'].replace(':','-') + '.json')
    atomic_write_json(archive_path, state)
    partial = (state['arxiv_exit'] or state.get('conference_failed')
               or state.get('conference_report', {}).get('counts', {}).get('failed')
               or state.get('conference_report', {}).get('remaining'))
    return 3 if partial else 0


def execute_unified_daily(args, expected_head):
    """Zero-GPU daily pipeline: deterministic digest sync, external-evidence batch prep, or unified apply & publish."""
    from papers.candidate_ledger import atomic_write_json
    from papers.digest_writer import sync_recent_digests_deterministic
    from papers.scheduler import periods
    from papers.unified_daily import apply_results, prepare_batches

    period = periods(datetime.now(ZONE))['daily']
    apply_paths = [Path(p) for p in (args.apply or ())]
    editorial_path = Path(args.editorial) if args.editorial else None

    if apply_paths or editorial_path is not None:
        applied = apply_results(
            apply_paths,
            editorial_path=editorial_path,
            days=args.days,
        )
        publish('daily unified', expected_head=expected_head, run_local_digests=False)
        head = git('rev-parse', 'HEAD', capture=True)
        state = {
            'started_at': datetime.now(ZONE).isoformat(),
            'completed_at': datetime.now(ZONE).isoformat(),
            'phase': 'complete',
            'mode': 'unified_apply',
            'arxiv_period': period,
            'arxiv_sha': head,
            'applied': applied,
        }
        atomic_write_json(DAILY_STATE, state)
        print(json.dumps({'mode': 'unified_apply', 'period': period, 'head': head, 'applied': applied}, ensure_ascii=False), flush=True)
        return 0

    from milestones.watch import daily as model_daily
    models = model_daily(period, remote=not args.no_fetch)
    if models.pop("path"):
        publish("model rankings", expected_head=expected_head, model_day=period)
        expected_head = git('rev-parse', 'HEAD', capture=True)
        models.update(ranking="published", head=expected_head)
    from milestones.trending import REPORTS
    atomic_write_json(REPORTS / f"publication-{period}.json", models)
    print(json.dumps({"models": models}, ensure_ascii=False), flush=True)

    sync_report = sync_recent_digests_deterministic(days=args.days)
    if sync_report['written_files']:
        publish('daily digests', expected_head=expected_head, run_local_digests=False)
        expected_head = git('rev-parse', 'HEAD', capture=True)

    manifest = prepare_batches(
        limit=args.limit,
        include_conferences=args.include_conferences,
        fetch_remote=not args.no_fetch,
        days=args.days,
    )
    state = {
        'started_at': datetime.now(ZONE).isoformat(),
        'completed_at': datetime.now(ZONE).isoformat(),
        'phase': 'complete' if not manifest['action_needed'] else 'prepared',
        'mode': 'unified_prepare',
        'arxiv_period': period,
        'arxiv_sha': expected_head,
        'manifest_path': str(Path(manifest['run_dir']) / 'manifest.json'),
        'action_needed': manifest['action_needed'],
    }
    atomic_write_json(DAILY_STATE, state)
    print(json.dumps({
        'mode': 'unified_prepare',
        'period': period,
        'head': expected_head,
        'digest_sync': sync_report,
        'models': models,
        'total_items': manifest['total_items'],
        'counts_by_mode': manifest['counts_by_mode'],
        'counts_by_source': manifest['counts_by_source'],
        'batch_files': manifest['batch_files'],
        'digest_packet': manifest['digest_packet'],
        'action_needed': manifest['action_needed'],
    }, ensure_ascii=False), flush=True)
    return 0


def execute(mode, args):
    del mode
    clean_pull()
    expected_head = git('rev-parse', 'origin/main', capture=True)
    if not getattr(args, 'legacy_local_model', False):
        return execute_unified_daily(args, expected_head)
    with model_service(args.service) as model:
        common = ['--model', model, '--workers', str(args.workers), '--timeout', str(args.timeout)]
        return execute_daily(args, model, common, expected_head)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=['daily'])
    parser.add_argument('--service', default=DEFAULT_SERVICE)
    parser.add_argument('--workers', type=int, default=DEFAULT_MODEL_WORKERS)
    parser.add_argument('--timeout', type=float, default=DEFAULT_MODEL_TIMEOUT_SECONDS)
    parser.add_argument('--limit', type=int, default=None, help='optional bounded daily attempt limit; default all')
    parser.add_argument('--days', type=int, default=8, help='digest sync window in days')
    parser.add_argument('--apply', action='append', default=[], help='apply unified single-pass result JSON file(s) and publish')
    parser.add_argument('--editorial', default=None, help='apply digest editorial/weekly packet JSON and publish')
    parser.add_argument('--include-conferences', action='store_true', help='include actionable conference items in unified prepare')
    parser.add_argument('--no-fetch', action='store_true', help='prepare from local caches only without remote HTTP calls')
    parser.add_argument('--legacy-local-model', action='store_true', help='opt-in legacy local SGLang/vLLM GPU loop')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args(argv)
    if (not 1 <= args.workers <= MAX_MODEL_WORKERS or (args.limit is not None and args.limit < 1) or args.timeout <= 0
            or args.service not in ALLOWED_SERVICES or not 1 <= args.days <= 30):
        parser.error(f'workers 1-{MAX_MODEL_WORKERS}, positive limit/timeout, days 1-30 and configured model service required')
    if args.dry_run:
        if not args.legacy_local_model:
            from papers.scheduler import periods
            day = periods(datetime.now(ZONE))['daily']
            print(json.dumps({
                'mode': args.mode,
                'engine': 'zero-gpu-unified',
                'limit': args.limit,
                'days': args.days,
                'include_conferences': args.include_conferences,
                'public_paths': PUBLIC,
                'model_snapshot': None if args.apply or args.editorial else
                    f'content/milestones/trending/{day}.json',
            }))
            return 0
        expected_model = os.environ.get('TOGOS_WSL_LLM_MODEL') or expected_model_for_service(args.service)
        print(json.dumps({'mode': args.mode, 'service': args.service, 'model': expected_model,
                          'workers': args.workers, 'timeout': args.timeout,
                          'limit': args.limit, 'inference_run_seconds': 7200, 'inference_rest_seconds': 600,
                          'public_paths': PUBLIC}))
        return 0
    if sys.platform != 'linux':
        parser.error('run this command inside WSL')
    signal.signal(signal.SIGTERM, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()))
    try:
        with lock('daily-request.lock', blocking=False) as acquired:
            if not acquired:
                print('Daily job already queued or running')
                return 0
            with lock('runtime.lock'):
                return execute(args.mode, args)
    except KeyboardInterrupt:
        print('Stopped; completed caches and batch checkpoint retained', flush=True)
        return 130
    except subprocess.TimeoutExpired as error:
        print(f'Command timed out after {error.timeout}s: {error.cmd}; '
              'completed results and checkpoints retained for retry', flush=True)
        return 130
    except (RuntimeError, subprocess.CalledProcessError) as error:
        print(str(error), file=sys.stderr, flush=True)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
