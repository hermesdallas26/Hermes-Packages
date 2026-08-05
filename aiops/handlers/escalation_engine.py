#!/usr/bin/env python3
"""
AIOps Escalation Engine with Auto-Approval Workflow

Handles escalation workflow for incidents and the 8-hour/36-hour auto-approval
mechanism for problems.

Author: AIOps System
"""

import sqlite3
import logging
from datetime import datetime, timedelta
from enum import Enum
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass
from contextlib import contextmanager
import json
import os
from pathlib import Path

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class LeadType(Enum):
    """Types of leads for escalation routing."""
    HERMES = "HERMES"
    OPS_MON_LEAD = "OPS-MON-LEAD"
    DEV_ARC_LEAD = "DEV-ARC-LEAD"
    SECURITY_COUNCIL = "SECURITY-COUNCIL"


class Priority(Enum):
    """Priority levels based on score."""
    CRITICAL = "CRITICAL"  # 90-100
    HIGH = "HIGH"          # 70-89
    MEDIUM = "MEDIUM"      # 40-69
    LOW = "LOW"            # 0-39


class ProblemStatus(Enum):
    """Problem workflow statuses."""
    PROPOSED = "PROPOSED"
    ACTIVE = "ACTIVE"
    RESOLVED = "RESOLVED"
    CANCELLED = "CANCELLED"


class IncidentStatus(Enum):
    """Incident statuses."""
    NEW = "NEW"
    IN_PROGRESS = "IN_PROGRESS"
    RESOLVED = "RESOLVED"
    CLOSED = "CLOSED"


@dataclass
class Config:
    """Configuration for escalation engine."""
    problem_auto_approve_hours: int = 36
    incident_auto_escalation_timeout_minutes: int = 5
    security_incident_escalation_timeout_minutes: int = 2
    log_retention_days: int = 30


@dataclass
class EscalationResult:
    """Result of an escalation operation."""
    success: bool
    message: str
    incident_id: Optional[str] = None
    assigned_to: Optional[str] = None
    escalation_time: Optional[datetime] = None


class EscalationEngine:
    """
    Escalation Engine for AIOps incident and problem management.
    
    Responsibilities:
    1. Route incidents to appropriate leads based on priority and type
    2. Implement time-boxed auto-approval (8hr incidents, 36hr problems)
    3. Track escalation timeouts and auto-approvals
    4. Integrate with Security Council for Critical/High incidents
    """
    
    def __init__(self, db_path: str = None):
        """
        Initialize the Escalation Engine.
        
        Args:
            db_path: Path to AIOps database. Defaults to ~/.hermes/aiops/database/aiops.db
        """
        if db_path is None:
            db_path = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"
        self.db_path = Path(db_path)
        self._ensure_db_path_exists()
        self.config = self._load_config()
    
    def _ensure_db_path_exists(self):
        """Ensure database directory exists."""
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
    
    def _get_connection(self) -> sqlite3.Connection:
        """Get database connection with row factory and proper pragmas."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        # Critical for production: WAL mode, foreign keys, busy timeout
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn
    
    def _load_config(self) -> Config:
        """Load configuration from database."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT key, value FROM aiops_config")
                config_dict = {row['key']: row['value'] for row in cursor.fetchall()}
                
                return Config(
                    problem_auto_approve_hours=int(config_dict.get('problem_auto_approve_hours', 36)),
                    incident_auto_escalation_timeout_minutes=int(config_dict.get('incident_auto_escalation_timeout_minutes', 5)),
                    security_incident_escalation_timeout_minutes=int(config_dict.get('security_incident_escalation_timeout_minutes', 2)),
                    log_retention_days=int(config_dict.get('log_retention_days', 30))
                )
        except Exception as e:
            logger.warning(f"Failed to load config from DB, using defaults: {e}")
            return Config()
    
    def escalate_incident(self, incident_id: str, reason: str, 
                         target_lead: LeadType = None) -> EscalationResult:
        """
        Escalate an incident to a lead.
        
        Args:
            incident_id: The incident ID
            reason: Reason for escalation
            target_lead: Target lead type (auto-detected if None)
            
        Returns:
            EscalationResult with operation status
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Get incident details
                cursor.execute(
                    "SELECT * FROM incidents WHERE id = ?",
                    (incident_id,)
                )
                incident = cursor.fetchone()
                
                if not incident:
                    return EscalationResult(
                        success=False,
                        message=f"Incident {incident_id} not found"
                    )
                
                # Auto-detect lead if not specified
                if target_lead is None:
                    target_lead = self._determine_lead(incident)
                
                escalation_time = datetime.now()
                
                # Update incident with escalation info
                cursor.execute(
                    """
                    UPDATE incidents 
                    SET escalated_to = ?, 
                        escalated_at = ?,
                        escalation_reason = ?,
                        assigned_to = ?,
                        status = ?
                    WHERE id = ?
                    """,
                    (
                        target_lead.value,
                        escalation_time.isoformat(),
                        reason,
                        target_lead.value,
                        IncidentStatus.IN_PROGRESS.value,
                        incident_id
                    )
                )
                
                # Log escalation
                cursor.execute(
                    """
                    INSERT INTO incident_escalation_log 
                    (incident_id, escalated_to, escalation_reason, escalated_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (incident_id, target_lead.value, reason, escalation_time.isoformat())
                )
                
                conn.commit()
                
                # Notify Security Council for Critical/High
                priority_score = incident['priority_score']
                if priority_score >= 70:
                    self._notify_security_council(incident_id, reason, priority_score)
                
                return EscalationResult(
                    success=True,
                    message=f"Incident escalated to {target_lead.value}",
                    incident_id=incident_id,
                    assigned_to=target_lead.value,
                    escalation_time=escalation_time
                )
                
        except Exception as e:
            logger.error(f"Error escalating incident {incident_id}: {e}")
            return EscalationResult(
                success=False,
                message=f"Escalation failed: {str(e)}"
            )
    
    def _determine_lead(self, incident: sqlite3.Row) -> LeadType:
        """Determine appropriate lead based on incident priority and type."""
        priority_score = incident['priority_score']
        security_override = incident['security_override']
        
        if priority_score >= 90 or security_override:
            return LeadType.HERMES
        elif priority_score >= 70:
            return LeadType.OPS_MON_LEAD
        else:
            # Medium/Low - route based on component
            return LeadType.OPS_MON_LEAD
    
    def route_to_lead(self, incident_id: str, lead_type: LeadType, 
                      reason: str = None) -> EscalationResult:
        """
        Route incident to specific lead type.
        
        Args:
            incident_id: The incident ID
            lead_type: Target lead type
            reason: Optional routing reason
            
        Returns:
            EscalationResult
        """
        return self.escalate_incident(
            incident_id, 
            reason or f"Routed to {lead_type.value}",
            lead_type
        )
    
    def _notify_security_council(self, incident_id: str, reason: str, 
                                  priority_score: int):
        """Notify Security Council of Critical/High priority incidents."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                notification_time = datetime.now()
                
                cursor.execute(
                    """
                    INSERT INTO security_notifications 
                    (incident_id, notification_type, priority_level, message, notified_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        incident_id,
                        "ESCALATION",
                        "CRITICAL" if priority_score >= 90 else "HIGH",
                        f"Incident escalated: {reason}",
                        notification_time.isoformat()
                    )
                )
                
                conn.commit()
                logger.info(f"Security Council notified for incident {incident_id}")
                
        except Exception as e:
            logger.error(f"Failed to notify Security Council: {e}")
    
    def process_problem_approval(self, problem_id: str, 
                                  approved_by: str = None) -> Dict[str, Any]:
        """
        Process problem approval (user or auto).
        
        Args:
            problem_id: The problem ID
            approved_by: User who approved (None for auto-approve)
            
        Returns:
            Dict with operation result
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    "SELECT * FROM problems WHERE id = ?",
                    (problem_id,)
                )
                problem = cursor.fetchone()
                
                if not problem:
                    return {
                        "success": False,
                        "message": f"Problem {problem_id} not found"
                    }
                
                if problem['status'] != ProblemStatus.PROPOSED.value:
                    return {
                        "success": False,
                        "message": f"Problem is not in PROPOSED status (current: {problem['status']})"
                    }
                
                activation_time = datetime.now()
                is_auto = approved_by is None
                
                cursor.execute(
                    """
                    UPDATE problems
                    SET status = ?,
                        activated_at = ?,
                        user_approved = ?,
                        user_approved_by = ?,
                        user_approved_at = ?,
                        auto_approved = ?,
                        auto_approved_at = ?
                    WHERE id = ?
                    """,
                    (
                        ProblemStatus.ACTIVE.value,
                        activation_time.isoformat(),
                        not is_auto,
                        approved_by,
                        activation_time.isoformat() if not is_auto else None,
                        is_auto,
                        activation_time.isoformat() if is_auto else None,
                        problem_id
                    )
                )
                
                # Log approval
                cursor.execute(
                    """
                    INSERT INTO problem_approval_log
                    (problem_id, approved_by, approved_at, is_auto_approve)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        problem_id,
                        approved_by or "SYSTEM",
                        activation_time.isoformat(),
                        is_auto
                    )
                )
                
                conn.commit()
                
                approval_type = "auto-approved" if is_auto else f"approved by {approved_by}"
                logger.info(f"Problem {problem_id} {approval_type}")
                
                return {
                    "success": True,
                    "message": f"Problem {approval_type}",
                    "problem_id": problem_id,
                    "status": ProblemStatus.ACTIVE.value,
                    "activated_at": activation_time.isoformat()
                }
                
        except Exception as e:
            logger.error(f"Error processing approval for problem {problem_id}: {e}")
            return {
                "success": False,
                "message": f"Approval failed: {str(e)}"
            }
    
    def reject_problem(self, problem_id: str, rejected_by: str, 
                       reason: str) -> Dict[str, Any]:
        """
        Reject a proposed problem.
        
        Args:
            problem_id: The problem ID
            rejected_by: User rejecting
            reason: Rejection reason
            
        Returns:
            Dict with operation result
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    "SELECT * FROM problems WHERE id = ?",
                    (problem_id,)
                )
                problem = cursor.fetchone()
                
                if not problem:
                    return {
                        "success": False,
                        "message": f"Problem {problem_id} not found"
                    }
                
                if problem['status'] != ProblemStatus.PROPOSED.value:
                    return {
                        "success": False,
                        "message": f"Problem is not in PROPOSED status"
                    }
                
                cancellation_time = datetime.now()
                
                cursor.execute(
                    """
                    UPDATE problems
                    SET status = ?,
                        cancelled_at = ?,
                        cancelled_by = ?,
                        cancellation_reason = ?,
                        user_rejected = ?,
                        user_rejection_reason = ?
                    WHERE id = ?
                    """,
                    (
                        ProblemStatus.CANCELLED.value,
                        cancellation_time.isoformat(),
                        rejected_by,
                        reason,
                        True,
                        reason,
                        problem_id
                    )
                )
                
                conn.commit()
                
                logger.info(f"Problem {problem_id} rejected by {rejected_by}")
                
                return {
                    "success": True,
                    "message": f"Problem rejected: {reason}",
                    "problem_id": problem_id,
                    "status": ProblemStatus.CANCELLED.value
                }
                
        except Exception as e:
            logger.error(f"Error rejecting problem {problem_id}: {e}")
            return {
                "success": False,
                "message": f"Rejection failed: {str(e)}"
            }
    
    def check_auto_approval_timeouts(self) -> Dict[str, Any]:
        """
        Check for incidents and problems pending auto-approval.
        
        Returns:
            Dict with list of auto-approved items
        """
        results = {
            "problems_auto_approved": [],
            "incidents_escalated": [],
            "checked_at": datetime.now().isoformat()
        }
        
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                # Check problems pending > 36 hours
                cursor.execute(
                    """
                    SELECT * FROM problems 
                    WHERE status = 'PROPOSED'
                    AND user_approved = FALSE
                    AND user_rejected = FALSE
                    AND auto_approved = FALSE
                    AND proposed_at IS NOT NULL
                    AND datetime(proposed_at, '+36 hours') <= datetime('now')
                    """
                )
                
                for problem in cursor.fetchall():
                    approval_result = self.process_problem_approval(problem['id'])
                    if approval_result['success']:
                        results["problems_auto_approved"].append({
                            "problem_id": problem['id'],
                            "auto_approved_at": datetime.now().isoformat()
                        })
                
                # Check incidents pending escalation > timeout
                timeout_map = {
                    LeadType.HERMES.value: self.config.security_incident_escalation_timeout_minutes,
                    LeadType.SECURITY_COUNCIL.value: self.config.security_incident_escalation_timeout_minutes
                }
                
                cursor.execute(
                    """
                    SELECT * FROM incidents
                    WHERE status = 'NEW'
                    AND escalated_to IS NULL
                    AND detected_at IS NOT NULL
                    """
                )
                
                for incident in cursor.fetchall():
                    detected_at = datetime.fromisoformat(incident['detected_at'])
                    threshold_lead = self._determine_lead(incident)
                    timeout_minutes = timeout_map.get(
                        threshold_lead.value, 
                        self.config.incident_auto_escalation_timeout_minutes
                    )
                    
                    if datetime.now() - detected_at > timedelta(minutes=timeout_minutes):
                        escalation = self.escalate_incident(
                            incident['id'],
                            f"Auto-escalated after {timeout_minutes} minutes",
                            threshold_lead
                        )
                        if escalation.success:
                            results["incidents_escalated"].append({
                                "incident_id": incident['id'],
                                "escalated_to": threshold_lead.value,
                                "escalated_at": datetime.now().isoformat()
                            })
                
                logger.info(f"Auto-approval check completed: {len(results['problems_auto_approved'])} problems, {len(results['incidents_escalated'])} incidents")
                
        except Exception as e:
            logger.error(f"Error checking auto-approval timeouts: {e}")
            results["error"] = str(e)
        
        return results
    
    def get_escalation_status(self, incident_id: str) -> Optional[Dict[str, Any]]:
        """
        Get escalation status for an incident.
        
        Args:
            incident_id: The incident ID
            
        Returns:
            Dict with escalation status or None
        """
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    SELECT id, status, priority_score, security_override,
                           escalated_to, escalated_at, escalation_reason, assigned_to
                    FROM incidents WHERE id = ?
                    """,
                    (incident_id,)
                )
                
                incident = cursor.fetchone()
                if not incident:
                    return None
                
                return {
                    "incident_id": incident['id'],
                    "status": incident['status'],
                    "priority_score": incident['priority_score'],
                    "security_override": incident['security_override'],
                    "escalated_to": incident['escalated_to'],
                    "escalated_at": incident['escalated_at'],
                    "escalation_reason": incident['escalation_reason'],
                    "assigned_to": incident['assigned_to'],
                    "requires_security_review": incident['priority_score'] >= 70 or incident['security_override']
                }
                
        except Exception as e:
            logger.error(f"Error getting escalation status: {e}")
            return None
    
    def get_pending_escalations(self) -> List[Dict[str, Any]]:
        """Get all incidents pending escalation."""
        try:
            with self._get_connection() as conn:
                cursor = conn.cursor()
                
                cursor.execute(
                    """
                    SELECT id, summary, priority_score, detected_at, status
                    FROM incidents
                    WHERE status = 'NEW'
                    AND escalated_to IS NULL
                    ORDER BY priority_score DESC, detected_at ASC
                    """
                )
                
                return [
                    {
                        "incident_id": row['id'],
                        "summary": row['summary'],
                        "priority_score": row['priority_score'],
                        "detected_at": row['detected_at'],
                        "status": row['status']
                    }
                    for row in cursor.fetchall()
                ]
                
        except Exception as e:
            logger.error(f"Error getting pending escalations: {e}")
            return []


# Convenience functions for direct usage
def escalate_incident(incident_id: str, reason: str, 
                      target_lead: str = None) -> EscalationResult:
    """Convenience function to escalate an incident."""
    engine = EscalationEngine()
    lead = LeadType(target_lead) if target_lead else None
    return engine.escalate_incident(incident_id, reason, lead)


def process_problem_approval(problem_id: str, approved_by: str = None) -> Dict[str, Any]:
    """Convenience function to approve a problem."""
    engine = EscalationEngine()
    return engine.process_problem_approval(problem_id, approved_by)


def reject_problem(problem_id: str, rejected_by: str, reason: str) -> Dict[str, Any]:
    """Convenience function to reject a problem."""
    engine = EscalationEngine()
    return engine.reject_problem(problem_id, rejected_by, reason)


def check_auto_approval_timeouts() -> Dict[str, Any]:
    """Convenience function to check auto-approval timeouts."""
    engine = EscalationEngine()
    return engine.check_auto_approval_timeouts()


def get_pending_escalations() -> List[Dict[str, Any]]:
    """Convenience function to get pending escalations."""
    engine = EscalationEngine()
    return engine.get_pending_escalations()


if __name__ == "__main__":
    # Quick test
    engine = EscalationEngine()
    print(f"Escalation Engine initialized with config: {engine.config}")
    pending = engine.get_pending_escalations()
    print(f"Pending escalations: {len(pending)}")