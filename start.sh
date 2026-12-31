#!/bin/sh
# Starts Parts Drawer on Linux and macOS.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.11 or newer is needed: https://www.python.org/downloads/"
  exit 1
fi
exec python3 app/server.py "$@"
