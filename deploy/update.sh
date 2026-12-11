#!/usr/bin/env bash
set -euo pipefail

APP_DIR="${APP_DIR:-$HOME/news-aggregator}"

git -C "$APP_DIR" pull --ff-only
exec bash "$APP_DIR/deploy/setup.sh"
