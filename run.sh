#!/bin/bash
# Activate venv and run the cleaner
source "$(dirname "$0")/.venv/bin/activate"
python "$(dirname "$0")/cleaner.py" "$@"
