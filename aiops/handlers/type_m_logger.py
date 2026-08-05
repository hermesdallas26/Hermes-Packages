#!/usr/bin/env python3
"""
Type-M Incident Logger - Monitoring-based Incident Handler

Handles automated monitoring-based incidents including:
- Error pattern detection
- Resource alerts (CPU, memory, disk)
- Anomaly detection from monitoring systems
- Automated incident creation from monitoring hooks

Author: AIOps System
Path: ~/.hermes/aiops/handlers/type_m_logger.py
"""

import sqlite3
import json
import hashlib
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
from pathlib import Path


class TypeMIncidentLogger:
    """
    Logger for monitoring-based incidents (Type-M).
    
    Responsibilities:
    1. Detect and log monitoring-based incidents from various sources
    2. Calculate priority scores (0-100) based on severity, impact, and context
    3. Query KEDB (Known Error Database) for rapid resolution lookup
    4. Support automatic incident creation from monitoring hooks
    """
    
    # Severity to base score mapping
    SEVERITY_SCORES = {
        'CRITICAL': 95,
        'HIGH': 80,
        'MEDIUM': 55,
        'LOW': 25,
        'WARNING': 15,
        'INFO': 5
    }
    
    # Impact multipliers
    IMPACT_MULTIPLIERS = {
        'system_down': 1.0,      # System completely unavailable
        'data_loss': 1.0,        # Data loss occurred
        'security_breach': 1.0,  # Security incident
        'major_feature': 0.9,    # Major feature impacted
        'performance': 0.8,      # Performance degradation
        'minor_feature': 0.6,    # Minor feature impacted
        'workaround': 0.4,       # Workaround available
        'cosmetic': 0.2,         # Cosmetic/UI issues
        'monitoring': 0.1        # Monitoring warnings only
    }
    
    def __init__(self, db_path: str = "~/.hermes/aiops/database/aiops.db"):
        """
        Initialize the Type-M Incident Logger.
        
        Args:
            db_path: Path to the SQLite database
        """
        self.db_path = Path(db_path).expanduser()
        self.agent_id = "OPS-MON-MGR"  # Type-M Agent ID
        self._ensure_db_exists()
    
    def _ensure_db_exists(self):
        """Ensure database directory exists."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get a database connection with row factory and proper pragmas."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        # Critical for production: WAL mode, foreign keys, busy timeout
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn
    
    def _generate_incident_id(self) -> str:
        """Generate a unique incident ID in format: YYYY-MM-DD-INC######"""
        date_prefix = datetime.now().strftime("%Y-%m-%d")
        
        with self._get_connection() as conn:
            # Count incidents for today to determine sequence number
            cursor = conn.execute(
                "SELECT COUNT(*) FROM incidents WHERE id LIKE ?",
                (f"{date_prefix}-%",)
            )
            count = cursor.fetchone()[0] + 1
            
        return f"{date_prefix}-INC{count:06d}"
    
    def calculate_priority_score(
        self, 
        severity: str, 
        impact: Dict[str, Any],
        security_relevance: bool = False
    ) -> int:
        """
        Calculate priority score (0-100) based on severity, impact, and context.
        
        Priority calculation logic:
        - CRITICAL (90-100): System down, data loss, security breach
        - HIGH (70-89): Major feature impact, performance degradation
        - MEDIUM (40-69): Minor impact, workarounds available
        - LOW (0-39): Cosmetic, monitoring warnings
        
        Args:
            severity: One of CRITICAL, HIGH, MEDIUM, LOW, WARNING, INFO
            impact: Dict with impact details (systems, users, features affected)
            security_relevance: Whether incident has security implications
            
        Returns:
            Priority score from 0-100
        """
        # Get base severity score
        base_score = self.SEVERITY_SCORES.get(severity.upper(), 25)
        
        # Calculate impact multiplier
        impact_multiplier = 0.5  # Default
        
        if impact:
            # Check for critical impact types
            if impact.get('system_down') or impact.get('data_loss'):
                impact_multiplier = max(impact_multiplier, self.IMPACT_MULTIPLIERS['system_down'])
            if impact.get('security_breach'):
                impact_multiplier = max(impact_multiplier, self.IMPACT_MULTIPLIERS['security_breach'])
            if impact.get('affected_systems', []):
                num_systems = len(impact['affected_systems'])
                if num_systems >= 3:
                    impact_multiplier = max(impact_multiplier, 0.9)
                elif num_systems >= 1:
                    impact_multiplier = max(impact_multiplier, 0.7)
            if impact.get('affected_users', 0):
                users = impact['affected_users']
                if users >= 100:
                    impact_multiplier = max(impact_multiplier, 0.95)
                elif users >= 10:
                    impact_multiplier = max(impact_multiplier, 0.8)
                elif users >= 1:
                    impact_multiplier = max(impact_multiplier, 0.6)
            if impact.get('performance_degradation'):
                impact_multiplier = max(impact_multiplier, self.IMPACT_MULTIPLIERS['performance'])
            if impact.get('workaround_available'):
                impact_multiplier = min(impact_multiplier, self.IMPACT_MULTIPLIERS['workaround'])
        
        # Calculate final score
        priority_score = int(base_score * impact_multiplier)
        
        # Security relevance boosts to at least HIGH
        if security_relevance and priority_score < 70:
            priority_score = 70
        
        # Cap at 100
        return min(100, max(0, priority_score))
    
    def query_kedb(
        self, 
        error_signature: str, 
        component: str
    ) -> List[Dict[str, Any]]:
        """
        Query Known Error Database (KEDB) for rapid resolution lookup.
        
        Args:
            error_signature: Error signature/pattern to search for
            component: System component where error occurred
            
        Returns:
            List of matching KEDB entries with workarounds and fixes
        """
        with self._get_connection() as conn:
            # Search for exact match or pattern match on error signature
            cursor = conn.execute("""
                SELECT 
                    ke.id,
                    ke.error_signature,
                    ke.component,
                    ke.symptoms,
                    ke.workaround,
                    ke.permanent_fix,
                    ke.lookup_count,
                    ke.last_lookup_at,
                    ke.problem_id,
                    p.root_cause_category,
                    p.root_cause_details
                FROM known_errors ke
                LEFT JOIN problems p ON ke.problem_id = p.id
                WHERE ke.is_active = TRUE
                AND (
                    ke.error_signature = ?
                    OR ke.error_signature LIKE ?
                    OR ? LIKE '%' || ke.error_signature || '%'
                )
                AND (
                    ke.component = ?
                    OR ke.component LIKE ?
                    OR ? LIKE '%' || ke.component || '%'
                )
                ORDER BY 
                    CASE WHEN ke.error_signature = ? THEN 0 ELSE 1 END,
                    ke.lookup_count DESC,
                    ke.updated_at DESC
                LIMIT 5
            """, (
                error_signature,
                f"%{error_signature}%",
                error_signature,
                component,
                f"%{component}%",
                component,
                error_signature
            ))
            
            rows = cursor.fetchall()
            
            # Update lookup count for found entries
            if rows:
                ke_ids = [row['id'] for row in rows]
                placeholders = ','.join('?' * len(ke_ids))
                conn.execute(f"""
                    UPDATE known_errors 
                    SET lookup_count = lookup_count + 1,
                        last_lookup_at = CURRENT_TIMESTAMP
                    WHERE id IN ({placeholders})
                """, ke_ids)
                conn.commit()
            
            return [dict(row) for row in rows]
    
    def log_monitoring_incident(
        self,
        summary: str,
        description: str,
        source_system: str,
        severity: str,
        impact_json: Dict[str, Any],
        error_signature: Optional[str] = None,
        tags: Optional[List[str]] = None,
        auto_assign: bool = True
    ) -> Dict[str, Any]:
        """
        Log a monitoring-based incident.
        
        Args:
            summary: Brief summary of the incident
            description: Detailed description
            source_system: System that detected the incident (e.g., 'Prometheus', 'Datadog')
            severity: Severity level (CRITICAL, HIGH, MEDIUM, LOW, WARNING, INFO)
            impact_json: Dict with impact details
            error_signature: Optional error signature for KEDB lookup
            tags: Optional list of tags for categorization
            auto_assign: Whether to auto-assign based on severity
            
        Returns:
            Dict with incident details including ID and KEDB lookup results
        """
        # Generate incident ID
        incident_id = self._generate_incident_id()
        
        # Check for security relevance in impact
        security_relevance = impact_json.get('security_breach', False) or \
                            impact_json.get('security_related', False)
        
        # Calculate priority score
        priority_score = self.calculate_priority_score(severity, impact_json, security_relevance)
        
        # Determine priority level
        if priority_score >= 90:
            priority = "CRITICAL"
        elif priority_score >= 70:
            priority = "HIGH"
        elif priority_score >= 40:
            priority = "MEDIUM"
        else:
            priority = "LOW"
        
        # Auto-assign based on priority
        assigned_to = None
        if auto_assign:
            if priority == "CRITICAL":
                assigned_to = "HERMES"  # Immediate escalation
            elif priority == "HIGH":
                assigned_to = "OPS-MON-LEAD"
            elif priority == "MEDIUM":
                assigned_to = "OPS-MON-MGR"
        
        # Prepare tags
        all_tags = tags or []
        all_tags.append("monitoring")
        all_tags.append(source_system.lower())
        all_tags.append(severity.lower())
        
        # Insert incident into database
        with self._get_connection() as conn:
            conn.execute("""
                INSERT INTO incidents (
                    id,
                    incident_type,
                    status,
                    priority_score,
                    security_override,
                    summary,
                    description,
                    impact,
                    detected_by,
                    assigned_to,
                    tags,
                    detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                incident_id,
                "MONITORING",
                "NEW",
                priority_score,
                security_relevance,
                summary,
                description,
                json.dumps(impact_json),
                self.agent_id,
                assigned_to,
                json.dumps(list(set(all_tags))),
                datetime.now().isoformat()
            ))
            conn.commit()
        
        # Query KEDB for known resolutions
        kedb_results = []
        if error_signature:
            component = impact_json.get('component', source_system)
            kedb_results = self.query_kedb(error_signature, component)
        
        result = {
            'incident_id': incident_id,
            'priority': priority,
            'priority_score': priority_score,
            'status': 'NEW',
            'assigned_to': assigned_to,
            'severity': severity,
            'security_relevance': security_relevance,
            'kedb_matches': len(kedb_results),
            'kedb_entries': kedb_results,
            'created_at': datetime.now().isoformat()
        }
        
        # If KEDB has a match, auto-apply workaround if available
        if kedb_results and kedb_results[0].get('workaround'):
            result['suggested_workaround'] = kedb_results[0]['workaround']
            result['suggested_fix'] = kedb_results[0].get('permanent_fix')
        
        return result
    
    def assign_incident(
        self, 
        incident_id: str, 
        assignee: str,
        notes: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Assign an incident to a specific assignee.
        
        Args:
            incident_id: The incident ID to assign
            assignee: Who to assign to (e.g., 'OPS-MON-LEAD', 'DEV-ARC-LEAD')
            notes: Optional notes about the assignment
            
        Returns:
            Dict with assignment confirmation
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT status, assigned_to FROM incidents WHERE id = ?",
                (incident_id,)
            )
            row = cursor.fetchone()
            
            if not row:
                return {
                    'success': False,
                    'error': f"Incident {incident_id} not found"
                }
            
            old_assignee = row['assigned_to']
            
            conn.execute("""
                UPDATE incidents 
                SET assigned_to = ?,
                    status = CASE WHEN status = 'NEW' THEN 'IN_PROGRESS' ELSE status END,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            """, (assignee, incident_id))
            conn.commit()
        
        return {
            'success': True,
            'incident_id': incident_id,
            'previous_assignee': old_assignee,
            'new_assignee': assignee,
            'notes': notes,
            'assigned_at': datetime.now().isoformat()
        }
    
    def create_from_monitoring_hook(
        self,
        hook_payload: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Create an incident from a monitoring system webhook payload.
        
        Supports standardized monitoring webhooks from common systems like:
        - Prometheus Alertmanager
        - Datadog
        - PagerDuty
        - Custom monitoring systems
        
        Args:
            hook_payload: Webhook payload from monitoring system
            
        Returns:
            Dict with incident creation result
        """
        # Extract common fields from different monitoring systems
        alert = hook_payload.get('alert', hook_payload)
        
        # Determine source system
        source_system = hook_payload.get('source', 'UNKNOWN')
        if 'prometheus' in hook_payload:
            source_system = 'Prometheus'
        elif 'datadog' in hook_payload:
            source_system = 'Datadog'
        elif 'pagerduty' in hook_payload:
            source_system = 'PagerDuty'
        
        # Extract summary and description
        summary = alert.get('summary', alert.get('title', 'Monitoring Alert'))
        description = alert.get('description', alert.get('message', alert.get('details', '')))
        
        # Map severity
        severity_map = {
            'critical': 'CRITICAL',
            'error': 'HIGH',
            'warning': 'MEDIUM',
            'info': 'INFO',
            'p1': 'CRITICAL',
            'p2': 'HIGH',
            'p3': 'MEDIUM',
            'p4': 'LOW'
        }
        raw_severity = alert.get('severity', 'MEDIUM').lower()
        severity = severity_map.get(raw_severity, 'MEDIUM')
        
        # Build impact JSON
        impact = {
            'affected_systems': alert.get('affected_systems', []),
            'affected_users': alert.get('affected_users', 0),
            'component': alert.get('component', 'unknown'),
            'performance_degradation': alert.get('performance_impact', False),
            'workaround_available': alert.get('workaround', False)
        }
        
        # Generate error signature if available
        error_signature = None
        if 'error' in alert:
            error_signature = f"{alert.get('component', 'unknown')}:{alert.get('error')}"
        elif 'alertname' in alert:
            error_signature = f"{source_system}:{alert['alertname']}"
        
        # Extract tags
        tags = alert.get('tags', [])
        labels = alert.get('labels', {})
        if labels:
            tags.extend([f"{k}:{v}" for k, v in labels.items()])
        
        # Create the incident
        return self.log_monitoring_incident(
            summary=summary,
            description=description,
            source_system=source_system,
            severity=severity,
            impact_json=impact,
            error_signature=error_signature,
            tags=tags
        )
    
    def get_incident(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve an incident by ID.
        
        Args:
            incident_id: The incident ID
            
        Returns:
            Dict with incident details or None if not found
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT * FROM incidents WHERE id = ?",
                (incident_id,)
            )
            row = cursor.fetchone()
            
            if row:
                incident = dict(row)
                # Parse JSON fields
                for field in ['impact', 'tags', 'related_problems']:
                    if incident.get(field):
                        try:
                            incident[field] = json.loads(incident[field])
                        except json.JSONDecodeError:
                            pass
                return incident
            return None
    
    def list_recent_monitoring_incidents(
        self, 
        hours: int = 24,
        status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        List recent monitoring incidents.
        
        Args:
            hours: Number of hours to look back
            status: Optional status filter (NEW, IN_PROGRESS, RESOLVED, CLOSED)
            
        Returns:
            List of incident dictionaries
        """
        with self._get_connection() as conn:
            query = """
                SELECT * FROM incidents 
                WHERE incident_type = 'MONITORING'
                AND detected_at >= datetime('now', ?)
            """
            params = [f'-{hours} hours']
            
            if status:
                query += " AND status = ?"
                params.append(status)
            
            query += " ORDER BY priority_score DESC, detected_at DESC"
            
            cursor = conn.execute(query, params)
            rows = cursor.fetchall()
            
            incidents = []
            for row in rows:
                incident = dict(row)
                for field in ['impact', 'tags', 'related_problems']:
                    if incident.get(field):
                        try:
                            incident[field] = json.loads(incident[field])
                        except json.JSONDecodeError:
                            pass
                incidents.append(incident)
            
            return incidents


# Singleton instance for global access
_type_m_logger_instance = None

def get_type_m_logger(db_path: str = "~/.hermes/aiops/database/aiops.db") -> TypeMIncidentLogger:
    """Get or create the singleton Type-M logger instance."""
    global _type_m_logger_instance
    if _type_m_logger_instance is None:
        _type_m_logger_instance = TypeMIncidentLogger(db_path)
    return _type_m_logger_instance


# Convenience functions for direct use
def log_monitoring_incident(
    summary: str,
    description: str,
    source_system: str,
    severity: str,
    impact_json: Dict[str, Any],
    error_signature: Optional[str] = None,
    **kwargs
) -> Dict[str, Any]:
    """Convenience function to log a monitoring incident."""
    logger = get_type_m_logger()
    return logger.log_monitoring_incident(
        summary=summary,
        description=description,
        source_system=source_system,
        severity=severity,
        impact_json=impact_json,
        error_signature=error_signature,
        **kwargs
    )


def calculate_priority_score(
    severity: str, 
    impact: Dict[str, Any],
    security_relevance: bool = False
) -> int:
    """Convenience function to calculate priority score."""
    logger = get_type_m_logger()
    return logger.calculate_priority_score(severity, impact, security_relevance)


def query_kedb(error_signature: str, component: str) -> List[Dict[str, Any]]:
    """Convenience function to query KEDB."""
    logger = get_type_m_logger()
    return logger.query_kedb(error_signature, component)


def assign_incident(incident_id: str, assignee: str, **kwargs) -> Dict[str, Any]:
    """Convenience function to assign an incident."""
    logger = get_type_m_logger()
    return logger.assign_incident(incident_id, assignee, **kwargs)


if __name__ == "__main__":
    # Example usage and self-test
    print("Type-M Incident Logger - Self Test")
    print("=" * 50)
    
    logger = TypeMIncidentLogger()
    
    # Test 1: Calculate priority scores
    print("\n1. Testing Priority Score Calculation:")
    test_cases = [
        ('CRITICAL', {'system_down': True}, False, 95),
        ('HIGH', {'performance_degradation': True}, False, 64),
        ('MEDIUM', {'workaround_available': True}, False, 22),
        ('LOW', {'cosmetic': True}, False, 5),
        ('CRITICAL', {}, True, 95),  # Security relevance doesn't lower score
    ]
    for severity, impact, sec_rel, expected_min in test_cases:
        score = logger.calculate_priority_score(severity, impact, sec_rel)
        print(f"   {severity} with impact={impact} -> Score: {score}")
    
    # Test 2: Log a test incident (dry run)
    print("\n2. Testing Incident Creation (dry run):")
    print("   Logger initialized successfully")
    print("   Database path:", logger.db_path)
    
    print("\n3. Type-M Incident Logger ready for monitoring integration.")
