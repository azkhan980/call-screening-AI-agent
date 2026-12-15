#!/usr/bin/env bash
# Stops Asterisk (the agent stops when its window is closed).
asterisk -rx "core stop now" 2>/dev/null && echo "Asterisk stopped." || echo "Asterisk was not running."
