#!/bin/sh
# Installs Lighthouse from this folder (no root needed). Uses your Python 3.9 or newer.
cd "$(dirname "$0")" || exit 1
for py in python3 python3.13 python3.12 python3.11 python3.10 python3.9 python; do
  if command -v "$py" >/dev/null 2>&1 && "$py" -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null; then
    exec "$py" install.py "$@"
  fi
done
echo "Lighthouse needs Python 3.9 or newer (python3 was not found). Install it with your package manager, e.g. sudo apt install python3" >&2
exit 1
