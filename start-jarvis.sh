#!/usr/bin/env bash
cd "$(dirname "$0")" || exit 1
if command -v python3 >/dev/null 2>&1; then
  exec python3 -m jarvis_pc gui
fi
echo "Python 3 is not installed. Install it from https://www.python.org/downloads/ and run this again."
exit 1
