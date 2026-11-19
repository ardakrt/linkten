"""Unified test runner for Python suites, Node unit tests, JS syntax, and Playwright browser checks."""

import argparse
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

JS_SYNTAX_DIRS = ('static', 'eklenti', 'electron', 'dashboard/ui')
JS_UNIT_TESTS = (
    'tests/js/test_clear_link.cjs',
    'tests/js/test_electron_fallback.cjs',
    'tests/js/test_extension_download.cjs',
    'tests/js/test_extension_recovery_and_facebook.cjs',
    'tests/js/test_home_recent.cjs',
    'tests/js/test_queue_layout.cjs',
)
BROWSER_TESTS = (
    'tests/browser/test_preparation_browser.cjs',
    'tests/browser/test_settings_browser.cjs',
    'tests/browser/test_desktop_ui_browser.cjs',
    'tests/browser/test_polling_browser.cjs',
)


def run_step(label: str, cmd: list[str]) -> bool:
    print(f'\n=== {label} ===')
    proc = subprocess.run(cmd, cwd=ROOT)
    return proc.returncode == 0


def run_python(suite: str | None) -> bool:
    start_dir = f'tests/{suite}' if suite else 'tests'
    return run_step(f'Python unittest ({start_dir})', [sys.executable, '-m', 'unittest', 'discover', '-s', start_dir, '-t', '.', '-v'])


def run_js_syntax() -> bool:
    files = []
    for rel in JS_SYNTAX_DIRS:
        files.extend(sorted((ROOT / rel).glob('*.js')))
    print(f'\n=== Node syntax check ({len(files)} files) ===')
    for path in files:
        proc = subprocess.run(['node', '--check', str(path)], cwd=ROOT)
        if proc.returncode != 0:
            print(f'FAIL: {path.relative_to(ROOT)}')
            return False
    print('OK: all JS files pass syntax check.')
    return True


def run_js_unit() -> bool:
    return run_step('Node unit tests', ['node', '--test', *JS_UNIT_TESTS])


def run_browser() -> bool:
    for rel in BROWSER_TESTS:
        if not run_step(f'Playwright browser ({rel})', ['node', rel]):
            return False
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--suite', choices=('akis', 'dashboard', 'ops'), help='Run only one Python sub-suite')
    parser.add_argument('--python-only', action='store_true', help='Run Python unittest suites only')
    parser.add_argument('--js-only', action='store_true', help='Run Node syntax + unit tests only')
    parser.add_argument('--browser', action='store_true', help='Also run Playwright browser scenario scripts')
    args = parser.parse_args(argv)

    ok = True
    if args.js_only:
        ok = run_js_syntax() and run_js_unit()
    elif args.python_only:
        ok = run_python(args.suite)
    else:
        ok = run_python(args.suite) and run_js_syntax() and run_js_unit()
        if ok and args.browser:
            ok = run_browser()
    return 0 if ok else 1


if __name__ == '__main__':
    raise SystemExit(main())
