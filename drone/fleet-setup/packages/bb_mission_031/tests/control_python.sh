#!/bin/bash
# PC only: runs control_python.py (the review fixes taken out one by one; the tests must notice).
cd "$(dirname "$0")" || exit 1
export PYTHONDONTWRITEBYTECODE=1 PYTHONIOENCODING=utf-8
exec python3 -B control_python.py
