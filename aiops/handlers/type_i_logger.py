"""
Type-I (Implementation) Incident Logger for AIOps

Handles implementation/update incidents with mandatory interview process.
Type-I incidents are triggered when agents make changes that cause issues.
"""

import sqlite3
import json
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any
from pathlib import Path

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class TypeIIncidentLogger:
    """
    Logger for Type-I (Implementation) incidents with interview flow.
    
    Key responsibilities:
    1. Log implementation incidents when agents make changes that cause issues
    2. Conduct interviews with source agents (Type-I specific requirement)
    3. Track interview status and handle timeouts
    4. Capture implementation lessons learned
    """
    
    def __init__(self, db_path: str = None):
        """
        Initialize the Type-I Incident Logger.
        
        Args:
            db_path: Path to the AIOps SQLite database. Defaults to ~/.hermes/aiops/database/aiops.db
        """
        if db_path is None:
            db_path = Path.home() / ".hermes" / "aiops" / "database" / "aiops.db"
        self.db_path = Path(db_path)
        self._ensure_db_path_exists()
        
    def _ensure_db_path_exists(self):
        """Ensure the database directory exists."""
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
        return conn
    
    def _generate_incident_id(self) -> str:
        """Generate a unique incident ID in format: YYYY-MM-DD-INCXXXXXX"""
        today = datetime.now().strftime("%Y-%m-%d")
        
        with self._get_connection() as conn:
            # Get the highest incident number for today
            cursor = conn.execute(
                "SELECT id FROM incidents WHERE id LIKE ? ORDER BY id DESC LIMIT 1",
                (f"{today}-%",)
            )
            result = cursor.fetchone()
            
            if result:
                # Extract the number and increment
                last_id = result[0]
                last_num = int(last_id.split("-INC")[-1])
                new_num = last_num + 1
            else:
                new_num = 1
            
            return f"{today}-INC{new_num:06d}"
    
    def log_implementation_incident(
        self,
        summary: str,
        description: str,
        source_agent_id: str,
        change_type: str,
        components_modified: List[str],
        impact_json: Dict[str, Any],
        detected_by: str = "TYPE-I-LOGGER",
        priority_score: int = 50,
        security_override: bool = False,
        security_override_reason: Optional[str] = None,
        tags: Optional[List[str]] = None
    ) -> str:
        """
        Log a new Type-I (Implementation) incident.
        
        This creates the incident record and initializes the interview process
        with status PENDING.
        
        Args:
            summary: Brief summary of the incident
            description: Detailed description of what happened
            source_agent_id: The agent that triggered the change (requires interview)
            change_type: Type of change (DEPLOYMENT, CONFIG_CHANGE, FEATURE_ADD, UPDATE, MIGRATION, OTHER)
            components_modified: List of components that were modified
            impact_json: JSON object describing impact (files, processes, workflows, systems)
            detected_by: Agent ID that detected the incident
            priority_score: Priority score 0-100 (default 50 for MEDIUM)
            security_override: Whether to override priority for security reasons
            security_override_reason: Reason for security override
            tags: Optional list of tags for categorization
            
        Returns:
            The incident ID
            
        Raises:
            ValueError: If change_type is not valid
        """
        valid_change_types = ["DEPLOYMENT", "CONFIG_CHANGE", "FEATURE_ADD", "UPDATE", "MIGRATION", "OTHER"]
        if change_type not in valid_change_types:
            raise ValueError(f"Invalid change_type: {change_type}. Must be one of {valid_change_types}")
        
        incident_id = self._generate_incident_id()
        
        with self._get_connection() as conn:
            # Create the incident record
            conn.execute(
                """
                INSERT INTO incidents (
                    id, incident_type, status, priority_score, security_override,
                    security_override_reason, summary, description, impact,
                    detected_by, source_agent_id, detected_at, tags
                ) VALUES (?, 'IMPLEMENTATION', 'NEW', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    priority_score,
                    security_override,
                    security_override_reason,
                    summary,
                    description,
                    json.dumps(impact_json),
                    detected_by,
                    source_agent_id,
                    datetime.now().isoformat(),
                    json.dumps(tags) if tags else None
                )
            )
            
            # Create the interview record with PENDING status
            conn.execute(
                """
                INSERT INTO incident_interviews (
                    incident_id, interview_status, interview_conducted_by
                ) VALUES (?, 'PENDING', ?)
                """,
                (incident_id, detected_by)
            )
            
            logger.info(f"Created Type-I incident {incident_id} for agent {source_agent_id}")
            
        return incident_id
    
    def conduct_agent_interview(
        self,
        incident_id: str,
        source_agent_id: str,
        timeout_minutes: int = 30
    ) -> Dict[str, Any]:
        """
        Conduct an interview with the source agent.
        
        This method simulates sending an interview request to the source agent
        and waiting for a response. In a real implementation, this would
        communicate with the agent's message queue or API.
        
        Args:
            incident_id: The incident to interview about
            source_agent_id: The agent to interview
            timeout_minutes: How long to wait for a response (default 30)
            
        Returns:
            Dict containing interview status and request details
        """
        # Build the interview request
        interview_request = self._build_interview_request(incident_id, source_agent_id)
        
        with self._get_connection() as conn:
            # Check if interview exists
            cursor = conn.execute(
                "SELECT interview_status FROM incident_interviews WHERE incident_id = ?",
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                raise ValueError(f"No interview found for incident {incident_id}")
            
            current_status = result[0]
            if current_status != 'PENDING':
                logger.warning(f"Interview for {incident_id} is not PENDING (status: {current_status})")
                return {
                    'status': current_status,
                    'incident_id': incident_id,
                    'message': f'Interview already in status: {current_status}'
                }
            
            # Update interview with request and timestamp
            conn.execute(
                """
                UPDATE incident_interviews
                SET interview_request = ?, interview_sent_at = ?
                WHERE incident_id = ?
                """,
                (interview_request, datetime.now().isoformat(), incident_id)
            )
            
            logger.info(f"Sent interview request for incident {incident_id} to agent {source_agent_id}")
            
        return {
            'status': 'INTERVIEW_SENT',
            'incident_id': incident_id,
            'source_agent_id': source_agent_id,
            'timeout_minutes': timeout_minutes,
            'interview_request': interview_request,
            'sent_at': datetime.now().isoformat()
        }
    
    def _build_interview_request(self, incident_id: str, source_agent_id: str) -> str:
        """Build the interview request message sent to the agent."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT summary, description, impact FROM incidents WHERE id = ?",
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                return f"Interview request for incident {incident_id}"
            
            summary, description, impact = result
            
            request = f"""
=== TYPE-I INCIDENT INTERVIEW REQUEST ===
Incident ID: {incident_id}
Agent: {source_agent_id}

SUMMARY: {summary}

DESCRIPTION:
{description}

IMPACT:
{impact}

=== QUESTIONS ===
1. What changes did you make prior to this incident?
2. What was the intended outcome of these changes?
3. Did you test the changes before deployment?
4. What rollback procedures were in place?
5. What log files or artifacts can you provide?
6. What would you do differently next time?

Please respond within 30 minutes with:
- Answers to the questions above
- Paths to any relevant log files
- Any additional context that may help with resolution

=== END INTERVIEW REQUEST ===
"""
            return request.strip()
    
    def record_interview_response(
        self,
        incident_id: str,
        agent_response: str,
        log_files: Optional[List[str]] = None
    ) -> Dict[str, Any]:
        """
        Record the source agent's response to the interview.
        
        Args:
            incident_id: The incident being interviewed about
            agent_response: The agent's response text
            log_files: Optional list of log file paths provided by the agent
            
        Returns:
            Dict with update status
            
        Raises:
            ValueError: If incident or interview not found
        """
        with self._get_connection() as conn:
            # Verify incident exists and is Type-I
            cursor = conn.execute(
                "SELECT incident_type, status FROM incidents WHERE id = ?",
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                raise ValueError(f"Incident {incident_id} not found")
            
            incident_type, incident_status = result
            if incident_type != 'IMPLEMENTATION':
                raise ValueError(f"Incident {incident_id} is not Type-I (IMPLEMENTATION)")
            
            # Update the interview record
            cursor = conn.execute(
                """
                UPDATE incident_interviews
                SET interview_status = 'COMPLETED',
                    source_agent_response = ?,
                    relevant_log_files = ?,
                    interview_completed_at = ?
                WHERE incident_id = ?
                """,
                (
                    agent_response,
                    json.dumps(log_files) if log_files else None,
                    datetime.now().isoformat(),
                    incident_id
                )
            )
            
            if cursor.rowcount == 0:
                raise ValueError(f"No interview record found for incident {incident_id}")
            
            # Update incident status to IN_PROGRESS
            if incident_status == 'NEW':
                conn.execute(
                    "UPDATE incidents SET status = 'IN_PROGRESS', first_response_at = ? WHERE id = ?",
                    (datetime.now().isoformat(), incident_id)
                )
            
            logger.info(f"Recorded interview response for incident {incident_id}")
            
        return {
            'status': 'SUCCESS',
            'incident_id': incident_id,
            'interview_status': 'COMPLETED',
            'completed_at': datetime.now().isoformat(),
            'log_files_provided': log_files or []
        }
    
    def mark_agent_unresponsive(self, incident_id: str) -> Dict[str, Any]:
        """
        Mark the source agent as unresponsive to the interview.
        
        This is called when the agent fails to respond within the timeout period.
        
        Args:
            incident_id: The incident to mark
            
        Returns:
            Dict with update status
        """
        with self._get_connection() as conn:
            # Update the interview status
            cursor = conn.execute(
                """
                UPDATE incident_interviews
                SET interview_status = 'AGENT_UNRESPONSIVE',
                    interview_completed_at = ?
                WHERE incident_id = ? AND interview_status = 'PENDING'
                """,
                (datetime.now().isoformat(), incident_id)
            )
            
            if cursor.rowcount == 0:
                # Check if it was already completed or doesn't exist
                cursor = conn.execute(
                    "SELECT interview_status FROM incident_interviews WHERE incident_id = ?",
                    (incident_id,)
                )
                result = cursor.fetchone()
                if result:
                    return {
                        'status': 'NO_CHANGE',
                        'incident_id': incident_id,
                        'current_status': result[0],
                        'message': f'Interview status is already {result[0]}'
                    }
                else:
                    raise ValueError(f"No interview found for incident {incident_id}")
            
            # Add a note to the incident about unresponsive agent
            conn.execute(
                """
                UPDATE incidents
                SET root_cause_details = COALESCE(root_cause_details, '') || ?
                WHERE id = ?
                """,
                (
                    f"\n[INTERVIEW TIMEOUT] Source agent marked unresponsive at {datetime.now().isoformat()}",
                    incident_id
                )
            )
            
            logger.warning(f"Marked agent as unresponsive for incident {incident_id}")
            
        return {
            'status': 'SUCCESS',
            'incident_id': incident_id,
            'interview_status': 'AGENT_UNRESPONSIVE',
            'marked_at': datetime.now().isoformat()
        }
    
    def check_interview_timeout(self, incident_id: str, timeout_minutes: int = 30) -> bool:
        """
        Check if an interview has timed out (PENDING for too long).
        
        Args:
            incident_id: The incident to check
            timeout_minutes: Timeout threshold in minutes
            
        Returns:
            True if timed out, False otherwise
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT interview_status, interview_sent_at
                FROM incident_interviews WHERE incident_id = ?
                """,
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                return False
            
            status, sent_at = result
            
            if status != 'PENDING':
                return False
            
            if not sent_at:
                # Interview not yet sent, can't be timed out
                return False
            
            sent_time = datetime.fromisoformat(sent_at)
            timeout_time = sent_time + timedelta(minutes=timeout_minutes)
            
            return datetime.now() > timeout_time
    
    def create_implementation_lesson(
        self,
        incident_id: str,
        lesson_data: Dict[str, Any]
    ) -> int:
        """
        Create an implementation lesson from the incident.
        
        This captures lessons learned from Type-I incidents to prevent
        similar issues in the future.
        
        Args:
            incident_id: The incident to create a lesson for
            lesson_data: Dictionary containing:
                - change_type: DEPLOYMENT, CONFIG_CHANGE, FEATURE_ADD, UPDATE, MIGRATION, OTHER
                - change_ticket_id: Optional reference to DevOrg change ticket
                - deployment_phase: PRE_DEPLOY, DEPLOY, POST_DEPLOY, VALIDATION, ROLLBACK
                - components_modified: List of components modified (can use from incident)
                - pre_change_state: JSON snapshot before change
                - post_change_state: JSON snapshot after change
                - issues_encountered: Description of issues
                - resolution_steps: Steps taken to resolve
                - rollback_performed: Whether rollback was needed
                - rollback_details: Details of rollback if performed
                - agent_lessons_learned: Agent's own reflection
                - applicable_to_future: Whether this lesson applies to future changes
                
        Returns:
            The lesson ID
            
        Raises:
            ValueError: If incident not found or not Type-I
        """
        with self._get_connection() as conn:
            # Verify incident exists and is Type-I
            cursor = conn.execute(
                "SELECT incident_type FROM incidents WHERE id = ?",
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                raise ValueError(f"Incident {incident_id} not found")
            
            incident_type = result[0]
            if incident_type != 'IMPLEMENTATION':
                raise ValueError(f"Incident {incident_id} is not Type-I (IMPLEMENTATION)")
            
            # Use components from lesson_data or empty list
            components = lesson_data.get('components_modified', [])
            
            cursor = conn.execute(
                """
                INSERT INTO implementation_lessons (
                    incident_id, change_type, change_ticket_id, deployment_phase,
                    components_modified, pre_change_state, post_change_state,
                    issues_encountered, resolution_steps, rollback_performed,
                    rollback_details, agent_lessons_learned, applicable_to_future
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    incident_id,
                    lesson_data.get('change_type', 'OTHER'),
                    lesson_data.get('change_ticket_id'),
                    lesson_data.get('deployment_phase', 'DEPLOY'),
                    json.dumps(components),
                    json.dumps(lesson_data.get('pre_change_state')) if lesson_data.get('pre_change_state') else None,
                    json.dumps(lesson_data.get('post_change_state')) if lesson_data.get('post_change_state') else None,
                    lesson_data.get('issues_encountered'),
                    lesson_data.get('resolution_steps'),
                    lesson_data.get('rollback_performed', False),
                    lesson_data.get('rollback_details'),
                    lesson_data.get('agent_lessons_learned'),
                    lesson_data.get('applicable_to_future', True)
                )
            )
            
            lesson_id = cursor.lastrowid
            
            logger.info(f"Created implementation lesson {lesson_id} for incident {incident_id}")
            
        return lesson_id
    
    def get_interview_status(self, incident_id: str) -> Dict[str, Any]:
        """
        Get the current interview status for an incident.
        
        Args:
            incident_id: The incident to check
            
        Returns:
            Dict with interview status details
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT interview_status, interview_sent_at, interview_completed_at,
                       interview_request, source_agent_response, relevant_log_files,
                       interview_conducted_by
                FROM incident_interviews WHERE incident_id = ?
                """,
                (incident_id,)
            )
            result = cursor.fetchone()
            
            if not result:
                return {'error': f'No interview found for incident {incident_id}'}
            
            return {
                'incident_id': incident_id,
                'interview_status': result[0],
                'interview_sent_at': result[1],
                'interview_completed_at': result[2],
                'interview_request': result[3],
                'source_agent_response': result[4],
                'relevant_log_files': json.loads(result[5]) if result[5] else [],
                'interview_conducted_by': result[6]
            }
    
    def get_pending_interviews(self) -> List[Dict[str, Any]]:
        """
        Get all interviews with PENDING status.
        
        Returns:
            List of pending interview records
        """
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT ii.*, i.summary, i.source_agent_id, i.priority_score
                FROM incident_interviews ii
                JOIN incidents i ON ii.incident_id = i.id
                WHERE ii.interview_status = 'PENDING'
                ORDER BY i.priority_score DESC, ii.interview_sent_at ASC
                """
            )
            
            rows = cursor.fetchall()
            results = []
            
            for row in rows:
                results.append({
                    'id': row[0],
                    'incident_id': row[1],
                    'interview_status': row[2],
                    'interview_sent_at': row[3],
                    'interview_completed_at': row[4],
                    'interview_conducted_by': row[7],
                    'incident_summary': row[8],
                    'source_agent_id': row[9],
                    'priority_score': row[10]
                })
            
            return results
    
    def auto_process_timeouts(self, timeout_minutes: int = 30) -> List[str]:
        """
        Automatically process timed-out interviews.
        
        Finds all PENDING interviews that have exceeded the timeout
        and marks them as AGENT_UNRESPONSIVE.
        
        Args:
            timeout_minutes: Timeout threshold in minutes
            
        Returns:
            List of incident IDs that were marked unresponsive
        """
        unresponsive = []
        
        with self._get_connection() as conn:
            cursor = conn.execute(
                """
                SELECT ii.incident_id, ii.interview_sent_at
                FROM incident_interviews ii
                WHERE ii.interview_status = 'PENDING'
                AND ii.interview_sent_at IS NOT NULL
                """
            )
            
            rows = cursor.fetchall()
            
            for row in rows:
                incident_id, sent_at = row
                
                if sent_at:
                    sent_time = datetime.fromisoformat(sent_at)
                    timeout_time = sent_time + timedelta(minutes=timeout_minutes)
                    
                    if datetime.now() > timeout_time:
                        self.mark_agent_unresponsive(incident_id)
                        unresponsive.append(incident_id)
        
        if unresponsive:
            logger.info(f"Marked {len(unresponsive)} interviews as unresponsive")
        
        return unresponsive


# Convenience functions for direct import
def log_implementation_incident(
    summary: str,
    description: str,
    source_agent_id: str,
    change_type: str,
    components_modified: List[str],
    impact_json: Dict[str, Any],
    **kwargs
) -> str:
    """
    Convenience function to log a Type-I incident without instantiating the class.
    
    See TypeIIncidentLogger.log_implementation_incident for full documentation.
    """
    logger = TypeIIncidentLogger()
    return logger.log_implementation_incident(
        summary=summary,
        description=description,
        source_agent_id=source_agent_id,
        change_type=change_type,
        components_modified=components_modified,
        impact_json=impact_json,
        **kwargs
    )


def conduct_agent_interview(
    incident_id: str,
    source_agent_id: str,
    timeout_minutes: int = 30
) -> Dict[str, Any]:
    """
    Convenience function to conduct an interview without instantiating the class.
    
    See TypeIIncidentLogger.conduct_agent_interview for full documentation.
    """
    logger = TypeIIncidentLogger()
    return logger.conduct_agent_interview(
        incident_id=incident_id,
        source_agent_id=source_agent_id,
        timeout_minutes=timeout_minutes
    )


def record_interview_response(
    incident_id: str,
    agent_response: str,
    log_files: Optional[List[str]] = None
) -> Dict[str, Any]:
    """
    Convenience function to record an interview response without instantiating the class.
    
    See TypeIIncidentLogger.record_interview_response for full documentation.
    """
    logger = TypeIIncidentLogger()
    return logger.record_interview_response(
        incident_id=incident_id,
        agent_response=agent_response,
        log_files=log_files
    )


def mark_agent_unresponsive(incident_id: str) -> Dict[str, Any]:
    """
    Convenience function to mark an agent unresponsive without instantiating the class.
    
    See TypeIIncidentLogger.mark_agent_unresponsive for full documentation.
    """
    logger = TypeIIncidentLogger()
    return logger.mark_agent_unresponsive(incident_id=incident_id)


def create_implementation_lesson(
    incident_id: str,
    lesson_data: Dict[str, Any]
) -> int:
    """
    Convenience function to create a lesson without instantiating the class.
    
    See TypeIIncidentLogger.create_implementation_lesson for full documentation.
    """
    logger = TypeIIncidentLogger()
    return logger.create_implementation_lesson(
        incident_id=incident_id,
        lesson_data=lesson_data
    )
