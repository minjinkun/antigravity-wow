"""Run the reproducible public regression suite, without a live App account."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
node = shutil.which('node')
if not node:
    raise SystemExit('Node.js is required for the full development test suite.')
environment = dict(os.environ, PYTHONIOENCODING='utf-8')
commands = [
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_patch.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_unlock.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_prompt_overlay.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_memory_overlay.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_agent_overlay.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_binary_patch.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_cli_patch.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_cli_patch_windows.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_goal_manager.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_gogo_plugin.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_gogo_plugin_installer.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_windows_install.py', '-v'],
    [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-p', 'test_reviewed_client.py', '-v'],
    [sys.executable, 'tests/export_native_fixture.py'],
    [node, 'tests/test_ui.cjs'],
    [node, 'tests/test_native_ui.cjs'],
]
for command in commands:
    result = subprocess.run(command, cwd=ROOT, env=environment, text=True, capture_output=True)
    if result.stdout:
        print(result.stdout, end='')
    if result.stderr:
        print(result.stderr, end='', file=sys.stderr)
    if result.returncode:
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            rendered = ' '.join(command).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
            print(f'::error file=tests/run_checks.py,title=Regression command failed::{rendered}')
            details = (result.stdout + result.stderr)[-6000:]
            details = details.replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')
            print(f'::error file=tests/run_checks.py,title=Regression output::{details}')
        raise SystemExit(result.returncode)
print('All public regression checks passed.')
