#!/usr/bin/env bash
# Lifts every brute-force block (e.g. your own phone after 5 mistyped passwords).
fail2ban-client unban --all 2>/dev/null && echo "All blocks lifted." || echo "Nothing to unblock (blocker not running)."
fail2ban-client status asterisk 2>/dev/null | grep -E "Currently banned" || true
