"""Canonical Linkten E2E Test Runner (Tiers 1-4 + Node Client Contracts).

Usage:
  python tests/e2e/run_e2e.py
  python tests/e2e/run_e2e.py --tier 1
  python tests/e2e/run_e2e.py --tier all --pattern "*share*"
  python tests/e2e/run_e2e.py --list
  python tests/e2e/run_e2e.py --json
"""

from __future__ import annotations

import argparse
import fnmatch
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import unittest

E2E_DIR = Path(__file__).resolve().parent
WORKSPACE_ROOT = E2E_DIR.parents[1]

TIER_FILES = {
    '1': 'test_tier1_features.py',
    '2': 'test_tier2_boundaries.py',
    '3': 'test_tier3_pairwise.py',
    '4': 'test_tier4_scenarios.py',
}


def _iter_suite_tests(suite: unittest.TestSuite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from _iter_suite_tests(item)
        else:
            yield item


def _discover_python_tests(tiers: list[str], pattern: str | None) -> dict[str, list[unittest.TestCase]]:
    if str(WORKSPACE_ROOT) not in sys.path:
        sys.path.insert(0, str(WORKSPACE_ROOT))
    loader = unittest.TestLoader()
    by_tier: dict[str, list[unittest.TestCase]] = {}
    for t in tiers:
        fname = TIER_FILES[t]
        suite = loader.discover(start_dir=str(E2E_DIR), pattern=fname, top_level_dir=str(WORKSPACE_ROOT))
        cases = list(_iter_suite_tests(suite))
        if pattern:
            pat = pattern.lower()
            cases = [c for c in cases if fnmatch.fnmatch(c.id().lower(), pat) or pat.strip('*') in c.id().lower()]
        by_tier[t] = cases
    return by_tier


def _discover_node_tests(pattern: str | None) -> list[str]:
    mjs_path = E2E_DIR / 'test_clients_e2e.mjs'
    if not mjs_path.is_file():
        return []
    text = mjs_path.read_text(encoding='utf-8')
    names = [
        m.group(2)
        for m in re.finditer(r"""^\s*test\(\s*(['"])(.*?)\1\s*,""", text, flags=re.MULTILINE)
    ]
    if pattern:
        pat = pattern.lower()
        names = [n for n in names if fnmatch.fnmatch(n.lower(), pat) or pat.strip('*') in n.lower()]
    return names


def _run_node_suite(pattern: str | None) -> dict:
    mjs_path = E2E_DIR / 'test_clients_e2e.mjs'
    if not mjs_path.is_file():
        return {'ran': 0, 'passed': 0, 'failed': 0, 'skipped': 0, 'exit_code': 0, 'output': ''}
    cmd = ['node', '--test']
    if pattern:
        cmd.extend(['--test-name-pattern', pattern.strip('*') or pattern])
    cmd.append(str(mjs_path))
    env = dict(os.environ)
    env['NODE_NO_WARNINGS'] = '1'
    proc = subprocess.run(cmd, cwd=str(WORKSPACE_ROOT), env=env, capture_output=True, text=True)
    combined = (proc.stdout or '') + ('\n' + proc.stderr if proc.stderr else '')
    passed = len(re.findall(r'^(?:\s*ok\s+\d+|\s*✔\s+)', combined, flags=re.MULTILINE))
    failed = len(re.findall(r'^(?:\s*not ok\s+\d+|\s*✖\s+)', combined, flags=re.MULTILINE))
    tests_m = re.search(r'# tests (\d+)', combined)
    pass_m = re.search(r'# pass (\d+)', combined)
    fail_m = re.search(r'# fail (\d+)', combined)
    skip_m = re.search(r'# skipped (\d+)', combined)
    if tests_m:
        ran = int(tests_m.group(1))
        passed = int(pass_m.group(1)) if pass_m else passed
        failed = int(fail_m.group(1)) if fail_m else failed
        skipped = int(skip_m.group(1)) if skip_m else 0
    else:
        ran = passed + failed
        skipped = 0
    return {
        'ran': ran,
        'passed': passed,
        'failed': failed,
        'skipped': skipped,
        'exit_code': proc.returncode,
        'output': combined,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Linkten E2E Test Suite Runner')
    parser.add_argument('--tier', default='all', choices=['1', '2', '3', '4', 'all'], help='Run a specific tier or all tiers')
    parser.add_argument('--pattern', default=None, help='Glob/substring filter for test IDs/names')
    parser.add_argument('--list', action='store_true', help='List discovered tests without executing')
    parser.add_argument('--json', action='store_true', help='Emit machine-readable JSON summary at the end')
    parser.add_argument('--skip-clients', action='store_true', help='Skip Node test_clients_e2e.mjs')
    args = parser.parse_args(argv)

    tiers = ['1', '2', '3', '4'] if args.tier == 'all' else [args.tier]
    by_tier = _discover_python_tests(tiers, args.pattern)
    include_clients = (not args.skip_clients) and (args.tier in ('1', 'all'))
    node_tests = _discover_node_tests(args.pattern) if include_clients else []

    if args.list:
        py_total = sum(len(v) for v in by_tier.values())
        summary = {
            'tiers': {t: [c.id() for c in cases] for t, cases in by_tier.items()},
            'counts': {t: len(cases) for t, cases in by_tier.items()},
            'python_total': py_total,
            'clients_node': node_tests,
            'grand_total': py_total + len(node_tests),
        }
        if args.json:
            print(json.dumps(summary, indent=2))
        else:
            for t in tiers:
                print(f'Tier {t} ({len(by_tier[t])} tests):')
                for c in by_tier[t]:
                    print(f'  {c.id()}')
            if include_clients:
                print(f'Clients Node ({len(node_tests)} tests):')
                for n in node_tests:
                    print(f'  test_clients_e2e.mjs::{n}')
            print(f'Total Python Tiers: {py_total} | Total Node Clients: {len(node_tests)} | Grand Total: {py_total + len(node_tests)}')
        return 0

    started = time.monotonic()
    tier_results: dict[str, dict] = {}
    any_failure = False

    for t in tiers:
        cases = by_tier[t]
        suite = unittest.TestSuite(cases)
        runner = unittest.TextTestRunner(verbosity=2 if not args.json else 0, stream=sys.stdout)
        print(f'\n=== Running Tier {t} ({len(cases)} tests) ===', flush=True)
        res = runner.run(suite)
        tier_results[f'tier_{t}'] = {
            'ran': res.testsRun,
            'passed': res.testsRun - len(res.failures) - len(res.errors) - len(res.skipped),
            'failures': len(res.failures),
            'errors': len(res.errors),
            'skipped': len(res.skipped),
            'failed_ids': [c.id() for c, _ in res.failures],
            'error_ids': [c.id() for c, _ in res.errors],
        }
        if not res.wasSuccessful():
            any_failure = True

    client_result = None
    if include_clients:
        print(f'\n=== Running Node Client Contracts ({len(node_tests)} tests) ===', flush=True)
        client_result = _run_node_suite(args.pattern)
        if not args.json and client_result['output']:
            print(client_result['output'])
        if client_result['exit_code'] != 0 or client_result['failed'] > 0:
            any_failure = True

    elapsed = round(time.monotonic() - started, 2)
    report = {
        'elapsed_seconds': elapsed,
        'tiers': tier_results,
        'clients_node': client_result,
        'success': not any_failure,
    }

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print('\n================ E2E SUMMARY ================')
        total_ran = 0
        total_pass = 0
        total_fail = 0
        total_err = 0
        for key, info in tier_results.items():
            total_ran += info['ran']
            total_pass += info['passed']
            total_fail += info['failures']
            total_err += info['errors']
            print(f"{key}: ran={info['ran']} pass={info['passed']} fail={info['failures']} err={info['errors']} skip={info['skipped']}")
        if client_result is not None:
            total_ran += client_result['ran']
            total_pass += client_result['passed']
            total_fail += client_result['failed']
            print(f"clients_node: ran={client_result['ran']} pass={client_result['passed']} fail={client_result['failed']} skip={client_result['skipped']}")
        print(f'TOTAL: ran={total_ran} pass={total_pass} fail={total_fail} err={total_err} elapsed={elapsed}s')

    return 0 if not any_failure else 1


if __name__ == '__main__':
    raise SystemExit(main())
