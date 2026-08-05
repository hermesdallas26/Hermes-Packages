#!/bin/bash
# PMOrg Consistency Check — verifies database schema, active/completed counts, stale briefings

echo "=== PMOrg Consistency Check ==="

# Check database schema
SCHEMA=$(sqlite3 ~/.hermes/pmorg.db ".schema" 2>/dev/null | wc -l)
if [ "$SCHEMA" -eq 0 ]; then
    echo "❌ pmorg.db has NO SCHEMA — all tracking is shadow-system"
    echo "   Run: sqlite3 ~/.hermes/pmorg.db < schema.sql"
    exit 1
fi

# Count active vs completed
python3 -c "
import sqlite3
from pathlib import Path
db = Path.home() / '.hermes/pmorg.db'
conn = sqlite3.connect(str(db))
c = conn.cursor()
c.execute(\"SELECT status, COUNT(*) FROM pm_projects GROUP BY status\")
for row in c.fetchall():
    print(f'  Projects [{row[0]}]: {row[1]}')
c.execute(\"SELECT status, COUNT(*) FROM pm_epics GROUP BY status\")
for row in c.fetchall():
    print(f'  Epics    [{row[0]}]: {row[1]}')
c.execute(\"SELECT status, COUNT(*) FROM pm_tasks GROUP BY status\")
for row in c.fetchall():
    print(f'  Tasks    [{row[0]}]: {row[1]}')
conn.close()
"

# Check for old briefings showing active work
OLD_BRIEFINGS=$(grep -l "in progress\|0/" ~/.hermes/briefings/pmorg_daily_*.md 2>/dev/null | wc -l)
echo "  Old briefings with 'in progress': $OLD_BRIEFINGS"

# Check for file-based tracking outside PMOrg
NOTIFICATIONS=$(find ~/.hermes -name "NOTIFICATION_*.md" -newer ~/.hermes/briefings/pmorg_daily_$(date -d '7 days ago' +%Y%m%d).md 2>/dev/null | wc -l)
WIKI_ENTITIES=$(find ~/.hermes/memory -name "proj_*.md" 2>/dev/null | xargs grep -l "status: in_progress\|status: active" 2>/dev/null | wc -l)
echo "  Recent RC notifications: $NOTIFICATIONS"
echo "  Wiki entities marked active: $WIKI_ENTITIES"

echo "=== Done ==="
