#!/bin/bash
# Monthly health + learning review for Dibur. Gathers non-interactive health
# signals and the real usage log, then asks Claude (headless) to review them
# and write a dated report under reports/ with concrete improvement ideas.
#
# Scheduled by ~/Library/LaunchAgents/com.yakir.dibur-review.plist.
set -uo pipefail
cd "$(dirname "$0")/.."
ROOT="$PWD"
STAMP="$(date +%Y-%m-%d)"
REPORTS="$ROOT/reports"
mkdir -p "$REPORTS"
FACTS="$REPORTS/.facts-$STAMP.txt"
DATA_DIR="$HOME/Library/Application Support/Dibur"

{
    echo "# Dibur monthly review facts — $STAMP"
    echo

    echo "## Unit tests"
    if [ -x .venv/bin/python ]; then
        .venv/bin/python -m unittest discover tests 2>&1 | tail -4
    else
        echo "VENV MISSING — .venv/bin/python not found (brew autoremove?)."
    fi
    echo

    echo "## App running now?"
    pgrep -fl "app/main.py" || echo "not running"
    echo

    echo "## Recent crash reports (python, last 40 days)"
    find "$HOME/Library/Logs/DiagnosticReports" -name 'python-*.ips' \
        -mtime -40 2>/dev/null | tail -5 || echo "none"
    echo

    echo "## Log: dictation volume"
    if [ -f dibur.log ]; then
        echo "transcriptions (->): $(grep -c ' -> ' dibur.log)"
        echo "empty transcriptions: $(grep -c 'Nothing transcribed' dibur.log)"
        echo "cancels: $(grep -c 'cancelled' dibur.log)"
        echo "errors (level E): $(grep -cE ' E \[' dibur.log)"
        echo "paste: no-focus fallbacks: $(grep -c 'No focused element' dibur.log)"
        echo
        echo "### low-RMS captures (possible silent input):"
        grep 'near-silent' dibur.log | tail -8 || echo "none"
        echo
        echo "### last 20 error/warn lines:"
        grep -E ' [EW] \[' dibur.log | tail -20 || echo "none"
    else
        echo "no dibur.log yet"
    fi
    echo

    echo "## Learning growth"
    if [ -f "$DATA_DIR/learning.json" ]; then
        .venv/bin/python - "$DATA_DIR/learning.json" <<'PY' 2>/dev/null || echo "unreadable"
import json, sys
d = json.load(open(sys.argv[1]))
print("fixes:", len(d.get("fixes", {})))
print("vocabulary:", len(d.get("vocabulary", [])))
PY
    else
        echo "no learning.json"
    fi
    echo

    echo "## History size"
    if [ -f "$DATA_DIR/history.db" ]; then
        sqlite3 "$DATA_DIR/history.db" "SELECT COUNT(*) || ' entries' FROM history;" 2>/dev/null || echo "unreadable"
    else
        echo "no history.db"
    fi
    echo

    echo "## Git status"
    git log --oneline -5
    echo "uncommitted: $(git status --porcelain | wc -l | tr -d ' ') files"
    echo

    echo "## Dependency freshness (pywhispercpp / PySide6)"
    .venv/bin/pip list --outdated 2>/dev/null | grep -iE 'pywhispercpp|pyside|sounddevice|wordfreq' || echo "all current or check failed"
} > "$FACTS" 2>&1

PROMPT="אתה סוקר את הבריאות והשיפור החודשי של 'דיבור' — אפליקציית הכתבה מקומית למק (הפרויקט כאן, ראה CLAUDE.md).

קרא את קובץ העובדות: $FACTS — הוא מכיל תוצאות טסטים, סטטיסטיקות לוג שימוש אמיתי, קריסות, צמיחת שכבת הלמידה, ומצב git.

כתוב דוח עברי תמציתי לקובץ reports/review-$STAMP.md עם:
1. **מצב בריאות** — טסטים עוברים? קריסות? venv תקין? (אם venv חסר — סמן דחוף, הפתרון ב-CLAUDE.md על brew autoremove).
2. **דפוסי שימוש** — יחס תמלולים ריקים/ביטולים/שגיאות מול תמלולים מוצלחים. הרבה 'near-silent' = בעיית מיקרופון. הרבה 'No focused element' = בעיית הדבקה.
3. **הזדמנויות שיפור** — עד 3 שינויים קונקרטיים בקוד ששווה לשקול, לפי מה שהלוג מראה. לכל אחד: הבעיה, הקובץ, וכיוון הפתרון. אל תמציא בעיות שהלוג לא מראה.
4. **תלויות** — אם pywhispercpp/PySide6 יש עדכון, ציין (אבל pywhispercpp דורש rebuild מ-source ל-Metal — ראה CLAUDE.md).

אל תשנה קוד. רק כתוב את הדוח. אם הכול תקין ואין דפוס בעייתי — תגיד את זה בפירוש, דוח קצר זה בסדר."

echo "$PROMPT" | claude --print \
    --allowedTools "Read,Bash,Glob,Grep,Write" \
    > "$REPORTS/.run-$STAMP.log" 2>&1

rm -f "$FACTS"
echo "Dibur review done: reports/review-$STAMP.md"
