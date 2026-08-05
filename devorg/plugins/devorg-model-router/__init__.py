"""devorg-model-router — routes delegated tasks to optimal models.

Subscribes to the ``resolve_delegation_model`` hook. When Hermes delegates
tasks to subagents, this plugin inspects the task goals, keyword-matches
each to one of the 63 agent identities in ``~/.hermes/config/models.yaml``,
calls ``ModelRouter.route()`` for the optimal model, and returns the
override to the delegation path.

If the router can't load, no keyword matches, or the route call fails,
the plugin returns ``None`` — delegation silently falls through to the
static ``delegation.model`` in config.yaml. Zero regression risk.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Any, Dict, List, Optional

import yaml

logger = logging.getLogger("devorg_model_router")

# ── Lazy singleton ──────────────────────────────────────────────────────

_router = None
_router_failed = False


def _get_router():
    """Lazy-load ModelRouter on first delegation. ~200ms init."""
    global _router, _router_failed
    if _router_failed:
        return None
    if _router is None:
        try:
            # Ensure devorg is importable
            devorg_root = os.path.expanduser("~/devorg")
            if devorg_root not in sys.path:
                sys.path.insert(0, devorg_root)
            from routing.model_router import ModelRouter  # noqa: F401

            _router = ModelRouter()
            logger.info("devorg ModelRouter loaded — %d agents mapped", len(_router.config.get("agent_mappings", {})))
        except Exception as e:
            logger.warning("Failed to load devorg ModelRouter: %s", e)
            _router_failed = True
            return None
    return _router


# ── Model profiles cache ──────────────────────────────────────────────────
# Cached lazy-load of ~/.hermes/config/model_profiles.yaml

_MODEL_PROFILES_PATH = os.path.expanduser("~/.hermes/config/model_profiles.yaml")
_model_profiles_cache: Dict[str, dict] = {}


def _load_model_profiles() -> Dict[str, dict]:
    """Load model_profiles.yaml and cache it. Returns dict or empty dict on failure."""
    global _model_profiles_cache
    if _model_profiles_cache:
        return _model_profiles_cache
    try:
        with open(_MODEL_PROFILES_PATH, "r") as f:
            data = yaml.safe_load(f)
        _model_profiles_cache = data.get("models", {}) if data else {}
        logger.info(
            "Loaded %d model profiles from %s",
            len(_model_profiles_cache),
            _MODEL_PROFILES_PATH,
        )
    except Exception as e:
        logger.warning("Failed to load model profiles from %s: %s", _MODEL_PROFILES_PATH, e)
        _model_profiles_cache = {}
    return _model_profiles_cache


def format_delegation_message(model_id: str, message: str) -> str:
    """Reformat a delegation message based on the target model's ``preferred_format``.

    Reads the model profile from ``~/.hermes/config/model_profiles.yaml`` for
    the given *model_id* and wraps *message* in the model's preferred format:

    ====================  ==================================================
    ``preferred_format``  Output style
    ====================  ==================================================
    ``xml_tags``          Wraps in ``<task>`` / ``<context>`` / ``<deliverables>`` XML tags
    ``markdown``          Uses ``## Task`` / ``## Context`` / ``## Deliverables`` sections
    ``plain_instructions``Plain text with ``TASK:`` / ``CONTEXT:`` / ``DELIVERABLES:`` prefixes
    ``code_blocks``       Wraps in triple-backtick code blocks with language hint
    ``unknown``           Pass through unchanged
    (anything else)       Pass through unchanged with a logged warning
    ====================  ==================================================

    If *model_id* is not found in the profile registry the message is returned
    unchanged and a warning is logged.
    """
    profiles = _load_model_profiles()
    profile = profiles.get(model_id)

    if profile is None:
        logger.warning("Unknown model_id '%s' — returning message unformatted", model_id)
        return message

    preferred_format = profile.get("preferred_format", "unknown")

    if preferred_format == "xml_tags":
        return (
            f"<task>\n{message}\n</task>\n"
            f"<context>\nDelegation for model: {model_id}\n</context>\n"
            f"<deliverables>\nComplete the task as described above.\n</deliverables>"
        )
    elif preferred_format == "markdown":
        return (
            f"## Task\n\n{message}\n\n"
            f"## Context\n\nDelegation for model: {model_id}\n\n"
            f"## Deliverables\n\nComplete the task as described above."
        )
    elif preferred_format == "plain_instructions":
        return (
            f"TASK:\n{message}\n\n"
            f"CONTEXT:\nDelegation for model: {model_id}\n\n"
            f"DELIVERABLES:\nComplete the task as described above."
        )
    elif preferred_format == "code_blocks":
        return (
            f"```delegation\n{message}\n```\n\n"
            f"```context\nDelegation for model: {model_id}\n```"
        )
    elif preferred_format == "unknown":
        return message
    else:
        logger.warning(
            "Unknown preferred_format '%s' for model '%s' — returning message unformatted",
            preferred_format,
            model_id,
        )
        return message


# ── Provider mapping ────────────────────────────────────────────────────
#
# ModelRouter returns ModelConfig with provider in {"anthropic", "openrouter",
# "local"}. Hermes routes everything through OpenRouter (base_url in
# config.yaml). We need to convert ModelRouter's internal IDs to the
# model strings Hermes sends to the OpenRouter API:
#
#   anthropic/claude-opus-4-8  →  "anthropic/claude-opus-4-8"  (unchanged)
#   openrouter/deepseek/ds-v4  →  "deepseek/deepseek-v4-pro"   (strip prefix)
#   local/gemma-4-e2b          →  "gemma-4b-it" + base_url


def _model_id_for_hermes(model_config) -> str:
    """Convert ModelRouter's full_model_id to the Hermes/OpenRouter model string."""
    full_id = model_config.full_model_id  # e.g. "openrouter/deepseek/ds-v4"
    provider = model_config.provider

    if provider == "openrouter":
        # Strip "openrouter/" prefix — OpenRouter's model ID is just
        # "deepseek/deepseek-v4-pro", not "openrouter/deepseek/deepseek-v4-pro"
        return model_config.model_name
    elif provider == "anthropic":
        # "anthropic/claude-opus-4-8" is the correct OpenRouter model ID
        return full_id
    elif provider == "local":
        # Local model — return model_name (e.g. "gemma-4b-it")
        return model_config.model_name
    else:
        return full_id


def _provider_for_hermes(model_config) -> str:
    """Return the provider string Hermes should use.

    Empty string = use default (OpenRouter via config.yaml base_url).
    Only set for local models that need a custom base_url.
    """
    if model_config.provider == "local":
        return "openai"  # Local LLM servers use OpenAI-compatible API
    return ""  # Default — routes through OpenRouter


def _base_url_for_hermes(model_config) -> str:
    """Return base_url override for the child agent. Empty = use default."""
    if model_config.provider == "local" and model_config.base_url:
        return model_config.base_url
    return ""


# ── Keyword matcher ─────────────────────────────────────────────────────
#
# Maps task goal text to agent_id. Checked top-to-bottom; first match wins.
# Organized by domain. This is intentionally simple keyword matching —
# Phase 3 can add embedding-based matching later.

_AGENT_KEYWORDS: List[tuple] = [
    # ── Security ──
    # Specific security roles BEFORE the general security_agent fallback
    (["mobile security", "mobile app security", "ios security", "android security"],
     "mobile_security_reviewer"),
    (["frontend security", "client-side security", "xss", "csrf"],
     "frontend_security_reviewer"),
    (["security remediat", "fix vulnerability", "patch security", "remediate"],
     "security_remediator"),
    (["security monitor", "security alert", "intrusion detect", "security sentinel"],
     "security_sentinel"),
    (["security qa", "security test review", "security code review"],
     "security_qa_reviewer"),
    (["email threat", "phishing", "malicious email", "email security"],
     "email_sentinel"),
    (["security archive", "security log archive", "security history"],
     "security_archivist"),
    (["security review", "vulnerability scan", "owasp", "cve", "pen test",
      "security audit", "threat model"],
     "security_auditor"),
    (["security agent", "security task", "security analys"],  # general fallback
     "security_agent"),

    # ── Infrastructure / DevOps ──
    # Reviewer before architect so "review infrastructure" doesn't match architect
    (["infrastructure review", "infra audit", "cloud review",
      "review infrastructure", "review cloud", "review infra"],
     "infrastructure_reviewer"),
    (["dockerfile", "docker compose", "container build", "container deplo"],
     "devops_agent"),
    (["terraform", "cloud infrastructure", "aws", "gcp", "azure infra", "iac ",
      "infrastructure architect", "infrastructure design"],
     "infrastructure_architect"),
    (["cloud engineer", "cloud config", "cloud setup", "kubernetes",
      "k8s", "helm", "kubectl"],
     "cloud_engineer"),
    (["deployment", "deploy to", "cd pipeline", "release deplo"],
     "deployment_engineer"),
    (["ops monitor", "operations monitor", "system health", "uptime check"],
     "ops_monitor"),
    (["ops steward", "operations maintain", "system maintain"],
     "ops_steward"),
    (["ops verif", "operations verif", "deployment verif"],
     "ops_verifier"),
    (["ops archiv", "operations archive", "ops history"],
     "ops_archivist"),
    (["ops custodian", "ops cleanup", "operations cleanup"],
     "ops_custodian"),
    (["incident detect", "incident alert", "pagerduty", "on-call alert"],
     "incident_detector"),
    (["incident log", "incident record", "incident doc"],
     "incident_logger"),
    (["log analys", "log analyze", "analyze log", "analyz log",
      "log review", "log scan", "log search"],
     "log_monitor"),
    (["log view", "log display", "tail log", "show log"],
     "log_viewer"),
    (["auto remediat", "automated fix", "self-heal", "auto-recover"],
     "auto_remediation_engine"),
    (["root cause", "rca ", "root-cause", "cause analys"],
     "root_cause_analyzer"),
    (["type_m", "type m", "type-m agent"],
     "type_m_agent"),

    # ── API / Backend / Frontend ──
    (["api design", "openapi", "rest endpoint", "graphql schema", "api architect"],
     "api_designer"),
    (["database schema", "sql query", "migration", "db design", "data model",
      "database architect"],
     "database_architect"),
    (["backend", "server-side", "api implement", "service implement"],
     "backend_agent"),
    (["frontend", "ui implement", "web client", "react", "vue", "angular"],
     "frontend_agent"),
    (["mobile implement", "ios app", "android app", "mobile develop"],
     "mobile_implementer"),
    (["mobile review", "mobile qa", "app review"],
     "mobile_reviewer"),
    (["diagram", "architecture diagram", "flowchart", "sequence diagram",
      "visual orchestrat"],
     "diagram_orchestrator"),

    # ── Research ──
    (["academic research", "literature review", "paper review", "citation"],
     "academic_researcher"),
    (["technical research", "tech research", "feasibility study"],
     "technical_researcher"),
    (["research coordinat", "research plan", "research orchestrate"],
     "research_coordinator"),
    (["ai research", "ml research", "model research", "llm research"],
     "ai_research_specialist"),
    (["ai research v2", "advanced ai research", "deep model research"],
     "ai_research_specialist_v2"),
    (["fact check", "verify claim", "source verif"],
     "fact_checker"),
    (["conference paper", "paper track", "publication track"],
     "conference_paper_tracker"),
    (["weekly deep dive", "deep dive analys", "weekly analys"],
     "weekly_deep_dive"),
    (["news analy", "news scan", "news monitor", "news digest"],
     "news_analyst"),
    (["newsletter", "newsletter parse", "newsletter digest"],
     "newsletter_parser"),
    (["openclaw", "osint", "open source intel"],
     "openclaw_intel"),
    (["social media", "social intel", "twitter monitor", "reddit scan"],
     "social_media_intel"),
    (["daily intel", "daily briefing", "daily digest", "daily collect"],
     "daily_intel_collector"),
    (["project idea", "idea analy", "project proposal analy"],
     "project_idea_analyzer"),

    # ── QA ──
    (["qa lead", "test lead", "test strategy", "qa strategy"],
     "qa_lead"),
    (["qa automation", "test automation", "automated test", "e2e test",
      "integration test"],
     "qa_automation_engineer"),
    (["manual qa", "manual test", "exploratory test", "test case"],
     "manual_qa_tester"),

    # ── PM / Coordination ──
    (["pm coordinat", "project coordinat", "sprint coordinat"],
     "pm_coordinator"),
    (["project plan", "sprint plan", "roadmap", "milestone plan"],
     "pm_planner"),
    (["process engineer", "workflow design", "process improv"],
     "pm_processengineer"),
    (["pm report", "status report", "project report", "burndown"],
     "pm_reporter"),
    (["problem manag", "issue track", "risk track", "problem track"],
     "problem_manager"),
    (["project track", "task track", "progress track"],
     "project_tracker"),
    (["skill develop", "skill track", "learning track"],
     "skill_development_tracker"),
    (["catalog", "asset catalog", "resource catalog", "inventory"],
     "catalog_manager"),

    # ── Architecture ──
    (["lead architect", "system design", "architecture design",
      "high-level design", "system architect"],
     "lead_architect"),
    (["cross platform", "multi-platform", "platform strategy"],
     "cross_platform_lead"),
    (["workflow optim", "process optim", "hermes workflow", "agent optim"],
     "hermes_workflow_optimizer"),

    # ── Docs ──
    (["documentation", "write docs", "api doc", "readme", "user guide",
      "technical writing"],
     "documentation_writer"),

    # ── UI/UX ──
    (["ui design", "ux design", "user experience", "wireframe", "mockup",
      "design system"],
     "ui_ux_designer"),
]


def _match_agent(goal: str) -> Optional[str]:
    """Match a task goal string to a devorg agent identity.

    Returns the agent_id if matched, or None to fall through to the
    static delegation model.
    """
    goal_lower = goal.lower()
    for keywords, agent_id in _AGENT_KEYWORDS:
        if any(kw in goal_lower for kw in keywords):
            return agent_id
    return None


def _estimate_tokens(goal: str) -> int:
    """Rough token estimation based on goal length."""
    word_count = len(goal.split())
    if word_count < 20:
        return 500
    elif word_count < 100:
        return 2000
    else:
        return 5000


# ── Hook callback ───────────────────────────────────────────────────────


def resolve_delegation_model(
    agent_model: Optional[str] = None,
    agent_provider: Optional[str] = None,
    tasks: Optional[List[dict]] = None,
    parent_agent=None,
    task_agent_id: Optional[str] = None,
    task_goal: Optional[str] = None,
    **kwargs,
) -> Optional[Dict[str, Any]]:
    """Hook callback: route delegated tasks to optimal models.

    Called by delegate_task() in two modes:

    1. **Batch mode** (tasks=[...]): Fires once before all children are built.
       Uses the first task's goal for keyword matching. Returns a single model
       override + fallback_chain for the whole batch.

    2. **Per-task mode** (task_agent_id=..., task_goal=...): Fires once per
       task in the child-building loop. If task_agent_id is set (from the task
       dict's "agent_id" field), uses it directly — no keyword matching needed.
       Returns model override + fallback_chain for that specific task.

    Returns a dict with model/provider/base_url/fallback_chain overrides,
    or None to let the static delegation config stand.
    """
    router = _get_router()
    if router is None:
        return None  # Silent no-op

    # ── Per-task mode ──
    if task_agent_id is not None:
        goal = task_goal or ""
        return _route_single(router, task_agent_id, goal)

    # ── Batch mode (backward compat with Phase 2) ──
    if not tasks:
        return None

    # Inspect the first task's goal for agent matching.
    first_goal = tasks[0].get("goal", "")
    if not first_goal:
        return None

    # If the first task has an explicit agent_id, use it directly.
    agent_id = tasks[0].get("agent_id")
    if agent_id is None:
        agent_id = _match_agent(first_goal)
    if agent_id is None:
        logger.debug("No agent match for goal: %s...", first_goal[:60])
        return None

    return _route_single(router, agent_id, first_goal)


def _route_single(
    router,
    agent_id: str,
    goal: str,
) -> Optional[Dict[str, Any]]:
    """Route a single task to the optimal model via ModelRouter.

    Returns a dict with model/provider/base_url/fallback_chain,
    or None on failure.
    """
    logger.info("Routing delegation via agent_id=%s (goal: %s...)", agent_id, goal[:40])

    try:
        decision = router.route(
            agent_id=agent_id,
            task_description=goal,
            estimated_tokens=_estimate_tokens(goal),
        )
    except Exception as e:
        logger.warning("ModelRouter.route() failed for agent_id=%s: %s", agent_id, e)
        return None

    model_id = _model_id_for_hermes(decision.model)
    provider = _provider_for_hermes(decision.model)
    base_url = _base_url_for_hermes(decision.model)

    # Build fallback chain in Hermes AIAgent.fallback_model format:
    # list of dicts with {"provider": ..., "model": ..., "base_url": ...}
    fallback_chain = []
    for fb_model in (decision.fallback_chain or []):
        fb_entry = {
            "provider": _provider_for_hermes(fb_model) or "openrouter",
            "model": _model_id_for_hermes(fb_model),
            "base_url": _base_url_for_hermes(fb_model),
        }
        fallback_chain.append(fb_entry)

    logger.info(
        "ModelRouter selected: %s (provider=%s, base_url=%s, reason=%s, est_cost=$%.4f, fallbacks=%d)",
        model_id,
        provider or "(default)",
        base_url or "(default)",
        decision.reason,
        decision.estimated_cost,
        len(fallback_chain),
    )

    result = {
        "model": model_id,
        "provider": provider,
        "base_url": base_url,
    }
    if fallback_chain:
        result["fallback_chain"] = fallback_chain
    return result


# ── Plugin registration ─────────────────────────────────────────────────


def register(ctx) -> None:
    """Register hooks with the Hermes plugin manager."""
    ctx.register_hook("resolve_delegation_model", resolve_delegation_model)
    logger.info("devorg-model-router plugin registered")
