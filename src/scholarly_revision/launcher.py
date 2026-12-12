'''Start the fully local Streamlit application.'''

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path


APP = Path(__file__).resolve().parent / 'ui' / 'studio_app.py'


def build_command(*, port: int, headless: bool) -> list[str]:
    return [
        sys.executable, '-m', 'streamlit', 'run', str(APP),
        '--server.address', 'localhost',
        '--server.port', str(port),
        '--server.headless', 'true' if headless else 'false',
        '--browser.gatherUsageStats', 'false',
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Run the local manuscript revision UI.')
    parser.add_argument('--port', type=int, default=8501)
    parser.add_argument('--headless', action='store_true')
    arguments = parser.parse_args(argv)
    url = f'http://localhost:{arguments.port}'
    print(f'Local URL: {url}', flush=True)
    command = build_command(port=arguments.port, headless=arguments.headless)
    if os.name == 'posix':
        # Preserve the launcher PID so terminate/stop signals reach Streamlit.
        os.execv(sys.executable, command)
    return subprocess.call(command)


if __name__ == '__main__':
    raise SystemExit(main())
