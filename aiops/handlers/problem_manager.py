#!/usr/bin/env python3
"""
AIOps Problem Manager - Phase 4 Implementation

Automated problem detection from incident patterns, correlation analysis,
and KEDB population from resolved problems.

Policy: >2 incidents in 7 days OR >3 incidents in 14 days = Problem candidate
"""

import sqlite3
import json
import hashlib
import logging
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Dict, List, Tuple, Any, Set
from dataclasses import dataclass, asdict
from pathlib import Path
from collections import defaultdict

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class ProblemStatus(Enum):
    """Problem workflow statuses."""
    PROPOSED = "PROPOSED"
    ACTIVE = "ACTIVE"
    RESOLVED = "RESOLVED"
    CANCELLED = "CANCELLED"


class RootCauseCategory(Enum):
    """Root cause categories for problems."""
    CONFIGURATION = "CONFIGURATION"
    CODE_DEFECT = "CODE_DEFECT"
    RESOURCE_EXHAUSTION = "RESOURCE_EXHAUSTION"
    EXTERNAL_DEPENDENCY = "EXTERNAL_DEPENDENCY"
    SECURITY = "SECURITY"
    PROCESS_FAILURE = "PROCESS_FAILURE"
    PLATFORM = "PLATFORM"
    UNKNOWN = "UNKNOWN"


@dataclass
class ProblemThresholds:
    """Detection thresholds for problem creation."""
    incidents_7_days: int = 2
    incidents_14_days: int = 3


@dataclass
class IncidentPattern:
    """Represents a detected pattern in incidents."""
    pattern_signature: str
    pattern_type: str
    pattern_description: str
    incident_ids: List[str]
    incident_count: int
    common_error_message: Optional[str]
    common_component: Optional[str]
    common_workflow: Optional[str]
    common_tags: List[str]
    first_seen: datetime
    last_seen: datetime
    detection_window_days: int
    suggested_problem_id: Optional[str] = None


@dataclass
class ProblemCandidate:
    """Candidate for problem creation."""
    title: str
    description: str
    related_incidents: List[str]
    incident_count: int
    first_occurred: datetime
    last_occurred: datetime
    root_cause_category: RootCauseCategory
    suggested_by: str
    confidence_score: float  # 0.0 - 1.0


class ProblemManager:
    """
    Problem Manager for AIOps - Phase 4
    
    Responsibilities:
    1. Detect incident patterns (>2/7d or >3/14d)
    2. Correlate related incidents
    3. Propose problems automatically
    4. Manage problem lifecycle (PROPOSED → ACTIVE → RESOLVED)
    5. Populate KEDB from resolved problems
    """
    
    def __init__(self, db_path: str = None):
        """Initialize Problem Manager."""
        if db_path is None:
            db_path = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"
        self.db_path = Path(db_path)
        self._ensure_db_path_exists()
        self.thresholds = self._load_thresholds()
        
    def _ensure_db_path_exists(self):
        """Ensure database directory exists."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get database connection with proper pragmas."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn
    
    def _load_thresholds(self) -> ProblemThresholds:
        """Load detection thresholds from config."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT key, value FROM aiops_config WHERE key LIKE 'problem_detection%'"
                )
                config = {row['key']: row['value'] for row in cursor.fetchall()}
                
                return ProblemThresholds(
                    incidents_7_days=int(config.get('problem_detection_threshold_7day', 2)),
                    incidents_14_days=int(config.get('problem_detection_threshold_14day', 3))
                )
        except Exception as e:
            logger.warning(f"Failed to load thresholds: {e}, using defaults")
            return ProblemThresholds()
    
    def _generate_problem_id(self) -> str:
        """Generate unique problem ID: YYYY-MM-DD-PRB000001"""
        today = datetime.now().strftime("%Y-%m-%d")
        
        with self._get_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT COUNT(*) FROM problems WHERE id LIKE ?",
                (f"{today}-%",)
            )
            count = cursor.fetchone()[0] + 1
            return f"{today}-PRB{count:06d}"
    
    def _generate_pattern_signature(self, incidents: List[Dict]) -> str:
        """Generate a hash signature for a pattern of incidents."""
        # Create signature from common attributes
        components = set()
        error_types = set()
        tags = set()
        
        for inc in incidents:
            impact = json.loads(inc.get('impact', '{}')) if inc.get('impact') else {}
            components.update(impact.get('systems', []))
            components.update(impact.get('processes', []))
            
            inc_tags = json.loads(inc.get('tags', '[]')) if inc.get('tags') else []
            tags.update(inc_tags)
            
            # Extract error type from summary
            summary = inc.get('summary', '')
            if 'error' in summary.lower():
                error_types.add(summary.split(':')[0] if ':' in summary else 'error')
        
        signature_data = {
            'components': sorted(components),
            'error_types': sorted(error_types),
            'tags': sorted(tags),
            'count': len(incidents)
        }
        
        signature_string = json.dumps(signature_data, sort_keys=True)
        return hashlib.sha256(signature_string.encode()).hexdigest()[:32]
    
    def scan_for_patterns(self, days: int = 14) -> List[IncidentPattern]:
        """
        Scan recent incidents for patterns.
        
        Args:
            days: Number of days to scan back
            
        Returns:
            List of detected patterns
        """
        patterns = []
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Get unresolved incidents from last N days (excluding CLOSED)
                cursor.execute(
                    """
                    SELECT * FROM incidents 
                    WHERE created_at >= datetime('now', ?)
                    AND status NOT IN ('CLOSED')
                    ORDER BY created_at DESC
                    """,
                    (f'-{days} days',)
                )
                
                incidents = [dict(row) for row in cursor.fetchall()]
                
                if len(incidents) < 2:
                    logger.info(f"Insufficient incidents ({len(incidents)}) for pattern detection")
                    return []
                
                # Group by common attributes
                pattern_groups = self._group_incidents_by_similarity(incidents)
                
                for group in pattern_groups:
                    if len(group) >= 2:  # Minimum 2 for a pattern
                        pattern = self._create_pattern_from_group(group)
                        patterns.append(pattern)
                        
                        # Store pattern in database
                        self._store_pattern(pattern)
                
                logger.info(f"Detected {len(patterns)} patterns from {len(incidents)} incidents")
                
        except Exception as e:
            logger.error(f"Error scanning for patterns: {e}")
        
        return patterns
    
    def _group_incidents_by_similarity(self, incidents: List[Dict]) -> List[List[Dict]]:
        """Group incidents by common attributes."""
        groups = defaultdict(list)
        
        for inc in incidents:
            # Create grouping key from tags and component
            tags = frozenset(json.loads(inc.get('tags', '[]')) if inc.get('tags') else [])
            impact = json.loads(inc.get('impact', '{}')) if inc.get('impact') else {}
            systems = frozenset(impact.get('systems', []))
            
            # Group by tags + systems hash
            key = hash((tags, systems))
            groups[key].append(inc)
        
        return list(groups.values())
    
    def _create_pattern_from_group(self, incidents: List[Dict]) -> IncidentPattern:
        """Create an IncidentPattern from a group of incidents."""
        incident_ids = [inc['id'] for inc in incidents]
        
        # Find common attributes
        all_tags = set()
        all_systems = set()
        error_messages = []
        
        for inc in incidents:
            tags = json.loads(inc.get('tags', '[]')) if inc.get('tags') else []
            all_tags.update(tags)
            
            impact = json.loads(inc.get('impact', '{}')) if inc.get('impact') else {}
            all_systems.update(impact.get('systems', []))
            
            if 'error' in inc.get('summary', '').lower():
                error_messages.append(inc['summary'])
        
        # Find common error message (if any)
        common_error = None
        if error_messages:
            # Use most common error prefix
            common_error = max(set(error_messages), key=error_messages.count)
        
        # Determine pattern type
        if all_systems:
            pattern_type = "component_failure"
        elif error_messages:
            pattern_type = "error_signature"
        else:
            pattern_type = "time_correlation"
        
        # Calculate detection window
        dates = [datetime.fromisoformat(inc['created_at']) for inc in incidents]
        first_seen = min(dates)
        last_seen = max(dates)
        window_days = (last_seen - first_seen).days + 1
        
        return IncidentPattern(
            pattern_signature=self._generate_pattern_signature(incidents),
            pattern_type=pattern_type,
            pattern_description=f"Pattern involving {len(incidents)} related incidents",
            incident_ids=incident_ids,
            incident_count=len(incidents),
            common_error_message=common_error,
            common_component=next(iter(all_systems)) if all_systems else None,
            common_workflow=None,
            common_tags=list(all_tags),
            first_seen=first_seen,
            last_seen=last_seen,
            detection_window_days=window_days
        )
    
    def _store_pattern(self, pattern: IncidentPattern):
        """Store pattern in database."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    INSERT OR REPLACE INTO incident_patterns
                    (pattern_signature, pattern_type, pattern_description, incident_ids,
                     incident_count, common_error_message, common_component, common_tags,
                     first_seen, last_seen, detection_window_days, detected_at, detected_by)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        pattern.pattern_signature,
                        pattern.pattern_type,
                        pattern.pattern_description,
                        json.dumps(pattern.incident_ids),
                        pattern.incident_count,
                        pattern.common_error_message,
                        pattern.common_component,
                        json.dumps(pattern.common_tags),
                        pattern.first_seen.isoformat(),
                        pattern.last_seen.isoformat(),
                        pattern.detection_window_days,
                        datetime.now().isoformat(),
                        "OPS-PRB-MGR"
                    )
                )
                conn.commit()
                
        except Exception as e:
            logger.error(f"Error storing pattern: {e}")
    
    def evaluate_problem_candidates(self) -> List[ProblemCandidate]:
        """
        Evaluate if detected patterns meet problem thresholds.
        
        Returns:
            List of problem candidates that exceed thresholds
        """
        candidates = []
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Get patterns from last 14 days
                cursor.execute(
                    """
                    SELECT * FROM incident_patterns
                    WHERE detected_at >= datetime('now', '-14 days')
                    AND problem_created = FALSE
                    """
                )
                
                patterns = [dict(row) for row in cursor.fetchall()]
                
                for pattern in patterns:
                    count_7d = self._count_incidents_in_window(
                        json.loads(pattern['incident_ids']), days=7
                    )
                    count_14d = pattern['incident_count']
                    
                    meets_7d = count_7d >= self.thresholds.incidents_7_days
                    meets_14d = count_14d >= self.thresholds.incidents_14_days
                    
                    if meets_7d or meets_14d:
                        incident_ids = json.loads(pattern['incident_ids'])
                        
                        # DEDUPLICATION CHECK: Skip if incidents already in open problem
                        if self._incidents_already_in_open_problem(incident_ids):
                            logger.info(f"Skipping duplicate problem candidate - incidents already in open problem")
                            continue
                        
                        candidate = self._create_problem_candidate(pattern, count_7d, count_14d)
                        candidates.append(candidate)
                        
                        logger.info(
                            f"Problem candidate: {candidate.title} "
                            f"(7d: {count_7d}, 14d: {count_14d})"
                        )
                
        except Exception as e:
            logger.error(f"Error evaluating candidates: {e}")
        
        return candidates
    
    def _count_incidents_in_window(self, incident_ids: List[str], days: int) -> int:
        """Count how many incidents in list occurred within last N days."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                placeholders = ','.join('?' * len(incident_ids))
                cursor.execute(
                    f"""
                    SELECT COUNT(*) FROM incidents
                    WHERE id IN ({placeholders})
                    AND created_at >= datetime('now', ?)
                    """,
                    (*incident_ids, f'-{days} days')
                )
                
                return cursor.fetchone()[0]
                
        except Exception as e:
            logger.error(f"Error counting incidents: {e}")
            return 0
    
    def _incidents_already_in_open_problem(self, incident_ids: List[str]) -> bool:
        """Check if any of these incidents are already in a PROPOSED or ACTIVE problem."""
        if not incident_ids:
            return False
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Get all PROPOSED and ACTIVE problems
                cursor.execute("""
                    SELECT related_incidents FROM problems 
                    WHERE status IN ('PROPOSED', 'ACTIVE')
                """)
                
                for row in cursor.fetchall():
                    problem_incidents = json.loads(row['related_incidents'] or '[]')
                    # Check if there's any overlap
                    overlap = set(incident_ids) & set(problem_incidents)
                    if overlap:
                        logger.info(f"Incidents {overlap} already in an open problem")
                        return True
                
                return False
                
        except Exception as e:
            logger.error(f"Error checking incident duplication: {e}")
            return False  # Assume no duplication on error, to avoid blocking
    
    def _create_problem_candidate(self, pattern: Dict, count_7d: int, 
                                   count_14d: int) -> ProblemCandidate:
        """Create a problem candidate from a pattern."""
        incident_ids = json.loads(pattern['incident_ids'])
        
        # Generate title from pattern
        if pattern['common_component']:
            title = f"Recurring issues in {pattern['common_component']}"
        elif pattern['common_error_message']:
            title = f"Pattern: {pattern['common_error_message'][:50]}"
        else:
            title = f"Incident pattern ({len(incident_ids)} occurrences)"
        
        # Generate description
        description = (
            f"Detected pattern of {len(incident_ids)} related incidents.\n"
            f"- 7-day count: {count_7d} (threshold: {self.thresholds.incidents_7_days})\n"
            f"- 14-day count: {count_14d} (threshold: {self.thresholds.incidents_14_days})\n"
            f"- Common tags: {', '.join(json.loads(pattern['common_tags']))}\n"
        )
        
        if pattern['common_component']:
            description += f"- Affected component: {pattern['common_component']}\n"
        
        # Determine root cause category
        if pattern['common_error_message'] and 'config' in pattern['common_error_message'].lower():
            category = RootCauseCategory.CONFIGURATION
        elif pattern['pattern_type'] == 'component_failure':
            # Check if the affected component is a gateway/platform component
            component = pattern.get('common_component', '') or ''
            tags = pattern.get('common_tags', []) or []
            is_platform = (
                any(kw in component.lower() for kw in ('gateway', 'telegram', 'platform', 'bot', 'polling'))
                or any(kw in str(tag).lower() for tag in tags for kw in ('gateway', 'telegram', 'platform', 'bot', 'polling', 'ziti', 'overlay'))
            )
            if is_platform:
                category = RootCauseCategory.PLATFORM
            else:
                category = RootCauseCategory.RESOURCE_EXHAUSTION
        else:
            category = RootCauseCategory.UNKNOWN
        
        # Calculate confidence based on threshold exceedance
        confidence = min(1.0, (count_7d / self.thresholds.incidents_7_days + 
                               count_14d / self.thresholds.incidents_14_days) / 2)
        
        return ProblemCandidate(
            title=title,
            description=description,
            related_incidents=incident_ids,
            incident_count=len(incident_ids),
            first_occurred=datetime.fromisoformat(pattern['first_seen']),
            last_occurred=datetime.fromisoformat(pattern['last_seen']),
            root_cause_category=category,
            suggested_by="OPS-PRB-MGR",
            confidence_score=confidence
        )
    
    def create_problem(self, candidate: ProblemCandidate) -> Optional[str]:
        """
        Create a problem from a candidate.
        
        Args:
            candidate: ProblemCandidate to create problem from
            
        Returns:
            Problem ID if created, None otherwise
        """
        try:
            problem_id = self._generate_problem_id()
            
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    INSERT INTO problems
                    (id, created_at, proposed_at, status, title, description,
                     root_cause_category, related_incidents, incident_count,
                     first_occurred, last_occurred, reported_in_weekly_report)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        problem_id,
                        datetime.now().isoformat(),
                        datetime.now().isoformat(),
                        ProblemStatus.PROPOSED.value,
                        candidate.title,
                        candidate.description,
                        candidate.root_cause_category.value,
                        json.dumps(candidate.related_incidents),
                        candidate.incident_count,
                        candidate.first_occurred.isoformat(),
                        candidate.last_occurred.isoformat(),
                        None  # Will be updated when reported
                    )
                )
                
                # Mark incidents as related to this problem
                for inc_id in candidate.related_incidents:
                    cursor.execute(
                        """
                        UPDATE incidents
                        SET related_problems = COALESCE(
                            json_insert(related_problems, '$[#]', ?),
                            json_array(?)
                        )
                        WHERE id = ?
                        """,
                        (problem_id, problem_id, inc_id)
                    )
                
                conn.commit()
                
                logger.info(f"Created problem {problem_id}: {candidate.title}")
                
                # Update pattern to mark problem created
                self._mark_pattern_problem_created(candidate.related_incidents, problem_id)
                
                return problem_id
                
        except Exception as e:
            logger.error(f"Error creating problem: {e}")
            return None
    
    def _mark_pattern_problem_created(self, incident_ids: List[str], problem_id: str):
        """Mark pattern as having problem created."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Find patterns containing these incidents
                placeholders = ','.join('?' * len(incident_ids))
                cursor.execute(
                    f"""
                    UPDATE incident_patterns
                    SET problem_created = TRUE,
                        suggested_problem_id = ?
                    WHERE json_array_length(
                        json_extract(incident_ids, '$')
                    ) > 0
                    AND incident_ids LIKE ?
                    """,
                    (problem_id, f'%"{incident_ids[0]}"%')
                )
                conn.commit()
                
        except Exception as e:
            logger.error(f"Error marking pattern: {e}")
    
    def auto_create_problems(self) -> List[str]:
        """
        Automatically create problems from candidates that meet thresholds.
        
        Returns:
            List of created problem IDs
        """
        created = []
        candidates = self.evaluate_problem_candidates()
        
        for candidate in candidates:
            # Only auto-create if confidence is high enough
            if candidate.confidence_score >= 0.7:
                problem_id = self.create_problem(candidate)
                if problem_id:
                    created.append(problem_id)
            else:
                logger.info(
                    f"Candidate '{candidate.title}' below auto-create threshold "
                    f"(confidence: {candidate.confidence_score:.2f})"
                )
        
        logger.info(f"Auto-created {len(created)} problems from {len(candidates)} candidates")
        return created
    
    def update_problem_with_workaround(self, problem_id: str, workaround: str,
                                       applied_by: str) -> bool:
        """
        Update problem with workaround information.
        
        Args:
            problem_id: Problem ID
            workaround: Workaround description
            applied_by: Who applied the workaround
            
        Returns:
            True if successful
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    UPDATE problems
                    SET workaround = ?,
                        workaround_applied = TRUE,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (workaround, datetime.now().isoformat(), problem_id)
                )
                
                # Log to history
                cursor.execute(
                    """
                    INSERT INTO problem_history
                    (problem_id, changed_by, old_status, new_status, change_reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        problem_id,
                        applied_by,
                        "WORKAROUND_ADDED",
                        "WORKAROUND_ADDED",
                        f"Workaround applied by {applied_by}"
                    )
                )
                
                conn.commit()
                logger.info(f"Added workaround to problem {problem_id}")
                return True
                
        except Exception as e:
            logger.error(f"Error updating problem with workaround: {e}")
            return False
    
    def resolve_problem(self, problem_id: str, permanent_fix: str,
                       resolved_by: str, root_cause_details: str = None) -> bool:
        """
        Mark problem as resolved with permanent fix.
        
        Args:
            problem_id: Problem ID
            permanent_fix: Description of permanent fix
            resolved_by: Who resolved it
            root_cause_details: Optional root cause details
            
        Returns:
            True if successful
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    UPDATE problems
                    SET status = ?,
                        resolved_at = ?,
                        permanent_fix = ?,
                        fix_applied_by = ?,
                        fix_verified_at = ?,
                        root_cause_details = COALESCE(?, root_cause_details),
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        ProblemStatus.RESOLVED.value,
                        datetime.now().isoformat(),
                        permanent_fix,
                        resolved_by,
                        datetime.now().isoformat(),
                        root_cause_details,
                        datetime.now().isoformat(),
                        problem_id
                    )
                )
                
                # Log to history
                cursor.execute(
                    """
                    INSERT INTO problem_history
                    (problem_id, changed_by, old_status, new_status, change_reason)
                    SELECT ?, ?, status, ?, ?
                    FROM problems WHERE id = ?
                    """,
                    (
                        problem_id,
                        resolved_by,
                        ProblemStatus.RESOLVED.value,
                        f"Problem resolved with permanent fix by {resolved_by}",
                        problem_id
                    )
                )
                
                conn.commit()
                
                logger.info(f"Resolved problem {problem_id}")
                
                # Optionally create KEDB entry
                self._create_kedb_entry_from_problem(problem_id)
                
                return True
                
        except Exception as e:
            logger.error(f"Error resolving problem: {e}")
            return False
    
    def _create_kedb_entry_from_problem(self, problem_id: str) -> bool:
        """
        Create KEDB entry from resolved problem.
        
        Args:
            problem_id: Problem ID
            
        Returns:
            True if KEDB entry created
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute("SELECT * FROM problems WHERE id = ?", (problem_id,))
                problem = cursor.fetchone()
                
                if not problem:
                    return False
                
                # Generate error signature
                error_signature = f"PROBLEM:{problem_id}"
                
                # Determine component
                related_incs = json.loads(problem['related_incidents'])
                if related_incs:
                    cursor.execute(
                        "SELECT impact FROM incidents WHERE id = ?",
                        (related_incs[0],)
                    )
                    inc = cursor.fetchone()
                    if inc and inc['impact']:
                        impact = json.loads(inc['impact'])
                        component = impact.get('systems', ['UNKNOWN'])[0]
                    else:
                        component = 'UNKNOWN'
                else:
                    component = 'UNKNOWN'
                
                # Create KEDB entry
                cursor.execute(
                    """
                    INSERT INTO known_errors
                    (problem_id, error_signature, component, symptoms,
                     workaround, permanent_fix, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        problem_id,
                        error_signature,
                        component,
                        problem['title'],
                        problem['workaround'],
                        problem['permanent_fix'],
                        datetime.now().isoformat()
                    )
                )
                
                conn.commit()
                logger.info(f"Created KEDB entry for problem {problem_id}")
                return True
                
        except Exception as e:
            logger.error(f"Error creating KEDB entry: {e}")
            return False
    
    def get_problem_status(self, problem_id: str) -> Optional[Dict]:
        """Get current status of a problem."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    SELECT p.*, 
                           (SELECT COUNT(*) FROM problem_history 
                            WHERE problem_id = p.id) as history_count
                    FROM problems p
                    WHERE p.id = ?
                    """,
                    (problem_id,)
                )
                
                row = cursor.fetchone()
                if row:
                    return dict(row)
                return None
                
        except Exception as e:
            logger.error(f"Error getting problem status: {e}")
            return None
    
    def get_open_problems(self) -> List[Dict]:
        """Get all open (PROPOSED or ACTIVE) problems."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    SELECT * FROM problems
                    WHERE status IN ('PROPOSED', 'ACTIVE')
                    ORDER BY 
                        CASE status
                            WHEN 'ACTIVE' THEN 1
                            WHEN 'PROPOSED' THEN 2
                        END,
                        created_at DESC
                    """
                )
                
                return [dict(row) for row in cursor.fetchall()]
                
        except Exception as e:
            logger.error(f"Error getting open problems: {e}")
            return []
    
    def run_detection_cycle(self) -> Dict[str, Any]:
        """
        Run a full problem detection cycle.
        
        Returns:
            Summary of detection cycle results
        """
        logger.info("Starting problem detection cycle")
        
        results = {
            "patterns_detected": 0,
            "candidates_found": 0,
            "problems_created": [],
            "timestamp": datetime.now().isoformat()
        }
        
        # Step 1: Scan for new patterns
        patterns = self.scan_for_patterns(days=14)
        results["patterns_detected"] = len(patterns)
        
        # Step 2: Evaluate candidates
        candidates = self.evaluate_problem_candidates()
        results["candidates_found"] = len(candidates)
        
        # Step 3: Auto-create problems
        created = self.auto_create_problems()
        results["problems_created"] = created
        
        logger.info(
            f"Detection cycle complete: {len(patterns)} patterns, "
            f"{len(candidates)} candidates, {len(created)} problems created"
        )
        
        return results


# Convenience functions for direct usage
def scan_for_patterns(days: int = 14) -> List[IncidentPattern]:
    """Convenience function to scan for patterns."""
    manager = ProblemManager()
    return manager.scan_for_patterns(days)


def evaluate_problem_candidates() -> List[ProblemCandidate]:
    """Convenience function to evaluate candidates."""
    manager = ProblemManager()
    return manager.evaluate_problem_candidates()


def auto_create_problems() -> List[str]:
    """Convenience function to auto-create problems."""
    manager = ProblemManager()
    return manager.auto_create_problems()


def run_detection_cycle() -> Dict[str, Any]:
    """Convenience function to run full detection cycle."""
    manager = ProblemManager()
    return manager.run_detection_cycle()


def get_open_problems() -> List[Dict]:
    """Convenience function to get open problems."""
    manager = ProblemManager()
    return manager.get_open_problems()


if __name__ == "__main__":
    # Quick test
    manager = ProblemManager()
    results = manager.run_detection_cycle()
    print(f"Detection cycle results: {json.dumps(results, indent=2, default=str)}")
    
    open_problems = manager.get_open_problems()
    print(f"\nOpen problems: {len(open_problems)}")
    for p in open_problems:
        print(f"  - {p['id']}: {p['title']} ({p['status']})")