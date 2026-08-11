#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -f config.json ]; then cp config.example.json config.json; fi
exec python3 brain.py
