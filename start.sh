#!/usr/bin/env bash
# Linux/macOS launcher; the logic lives in start.py. Usage: ./start.sh [port]
cd "$(dirname "$0")"
exec "$(command -v python3 || command -v python)" start.py "$@"
