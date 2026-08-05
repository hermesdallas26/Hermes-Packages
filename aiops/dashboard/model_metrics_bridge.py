#!/usr/bin/env python3
"""
Model Metrics Bridge Script
============================
Aggregates per-model usage metrics from benchmark results, model profiles,
and cost data, then writes model_metrics.json for the dashboard.

Sources:
  - ~/.hermes/projects/model-prompt-efficiency/benchmark_results.json (65 test cases)
  - ~/.hermes/config/model_profiles.yaml (tier, best_for, avoid_for)
  - ~/.hermes/dashboard/data/cost-snapshot.json (CAD/OpenRouter cost data)

Output: ~/.hermes/dashboard/data/model_metrics.json
Synced to: controller ~/.hermes/dashboard/data/model_metrics.json

Cron (recommended): every 30 minutes
  */30 * * * * cd ~/.hermes/aiops/dashboard && python3 model_metrics_bridge.py >> ~/.hermes/logs/model-metrics-bridge.log 2>&1
"""

import json
import os
import re
import ssl
import sys
import subprocess
from pathlib import Path
from datetime import datetime
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError

HERMES_HOME = Path.home() / ".hermes"
DATA_DIR = HERMES_HOME / "dashboard" / "data"
OUTPUT_FILE = DATA_DIR / "model_metrics.json"

# Source paths
BENCHMARK_FILE = HERMES_HOME / "projects" / "model-prompt-efficiency" / "benchmark_results.json"
PROFILES_FILE = HERMES_HOME / "config" / "model_profiles.yaml"
COST_SNAPSHOT = DATA_DIR / "cost-snapshot.json"

# OpenRouter API
OR_API = "https://openrouter.ai/api/v1"


def log(msg: str):
    ts = datetime.now().isoformat()
    print(f"[{ts}] {msg}", flush=True)


def load_json(path: Path) -> dict | list:
    """Load JSON from a file, returning empty dict on failure."""
    try:
        if path.exists():
            return json.loads(path.read_text())
    except Exception as e:
        log(f"  WARNING: Could not load {path}: {e}")
    return {}


def load_yaml_simple(path: Path) -> dict:
    """Minimal YAML parser for model_profiles.yaml — extracts model blocks."""
    if not path.exists():
        log(f"  WARNING: Profiles file not found: {path}")
        return {}

    models = {}
    text = path.read_text()
    current_model = None
    current_block = []

    for line in text.splitlines():
        m = re.match(r'^  ([\w/_.-]+):$', line)
        if m:
            # Save previous model block
            if current_model:
                models[current_model] = _parse_profile_block(current_block)
            current_model = m.group(1)
            current_block = []
        elif current_model is not None:
            current_block.append(line)

    # Don't forget the last model
    if current_model:
        models[current_model] = _parse_profile_block(current_block)

    return models


def _parse_profile_block(lines: list) -> dict:
    """Parse the indented key-value pairs in a model profile block."""
    profile = {}
    current_key = None
    current_list = []

    for line in lines:
        # Skip empty lines
        if not line.strip():
            continue

        # Top-level key:value (indented 4 spaces)
        m = re.match(r'    (\w[\w_]*):\s*(.*)', line)
        if m:
            # Save previous list if any
            if current_key and current_list:
                profile[current_key] = current_list
                current_list = []

            key = m.group(1)
            value = m.group(2).strip()

            if key in ('best_for', 'avoid_for', 'known_quirks'):
                current_key = key
                current_list = []
                if value.startswith('- '):
                    current_list.append(value[2:])
            elif key == 'models':
                pass  # skip top-level key
            else:
                profile[key] = value

        # List items (- item)
        m2 = re.match(r'      - (.+)', line)
        if m2 and current_key:
            current_list.append(m2.group(1).strip())

    # Save last list
    if current_key and current_list:
        profile[current_key] = current_list

    return profile


def fetch_openrouter_usage(api_key: str) -> dict:
    """Fetch usage data from OpenRouter API."""
    if not api_key:
        return {}

    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE

    try:
        req = Request(
            f"{OR_API}/usage",
            headers={"Authorization": f"Bearer {api_key}"}
        )
        with urlopen(req, timeout=10, context=ctx) as resp:
            return json.loads(resp.read().decode())
    except Exception as e:
        log(f"  WARNING: OpenRouter usage fetch failed: {e}")
        return {}


def get_openrouter_api_key() -> str:
    """Get OpenRouter API key from env or .env file."""
    key = os.environ.get("OPENROUTER_API_KEY", "")
    if key:
        return key

    env_path = HERMES_HOME / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            if line.startswith("OPENROUTER_API_KEY="):
                return line.split("=", 1)[1].strip()
    return ""


def generate_recommendation(metrics: dict) -> str:
    """Generate a concise recommendation for a model based on its metrics."""
    recs = []

    # Efficiency recommendation
    avg_cost = metrics.get("avg_cost", 0)
    avg_latency = metrics.get("avg_latency_ms", 0)
    success_rate = metrics.get("success_rate", 100)
    tier = metrics.get("tier", "unknown")
    benchmark_format = metrics.get("benchmark_format", "unknown")

    # Check for poor performers
    if success_rate < 60:
        recs.append("⚠️ Low success rate — investigate stability")
    elif success_rate < 80:
        recs.append("⚠️ Moderate success rate — monitor")

    # Cost efficiency
    if tier == "Lite" and avg_cost < 0.01:
        recs.append("💰 Best value — lowest cost")
    elif tier == "Ultra" and avg_cost > 0.05:
        recs.append("💎 Premium quality — use for critical tasks only")

    if avg_latency > 10000:
        recs.append("🐢 High latency — not suitable for real-time")
    elif avg_latency < 1000:
        recs.append("⚡ Low latency — ideal for real-time")

    # Format recommendation
    if benchmark_format == "plain_instructions":
        recs.append("📝 Use plain instruction prompts")
    elif benchmark_format == "markdown":
        recs.append("📝 Use markdown-formatted prompts")
    elif benchmark_format == "xml_tags":
        recs.append("📝 Use XML-tagged prompts")

    # Tier-specific
    if tier == "Local" and success_rate == 0:
        recs.append("⚠️ Service not running — check local deployment")

    return " | ".join(recs) if recs else "✅ No issues found"


def main():
    log("Model metrics bridge started")

    # Step 1: Load benchmark results
    benchmark_data = load_json(BENCHMARK_FILE)
    if not benchmark_data:
        log("  ERROR: No benchmark data found — cannot generate metrics")
        sys.exit(1)

    log(f"  Loaded {len(benchmark_data)} benchmark test cases")

    # Step 2: Load model profiles
    profiles = load_yaml_simple(PROFILES_FILE)
    log(f"  Loaded {len(profiles)} model profiles")

    # Step 3: Load cost snapshot
    cost_data = load_json(COST_SNAPSHOT)
    by_model = cost_data.get("by_model", {}).get("models", []) if cost_data else []
    log(f"  Loaded cost data for {len(by_model)} models")

    # Step 4: Try OpenRouter usage API
    or_key = get_openrouter_api_key()
    or_usage = fetch_openrouter_usage(or_key)
    if or_usage:
        log(f"  Fetched OpenRouter usage data")
    else:
        log("  No OpenRouter usage data available")

    # Step 5: Aggregate per model
    model_tests = {}
    for test in benchmark_data:
        model_id = test.get("model_id", "unknown")
        if model_id not in model_tests:
            model_tests[model_id] = []
        model_tests[model_id].append(test)

    # Build model metrics
    model_metrics = []
    for model_id, tests in sorted(model_tests.items()):
        total_tests = len(tests)
        successful = sum(1 for t in tests if t.get("success", False))
        follows_instructions = sum(1 for t in tests if t.get("follows_instructions", False))

        total_input_tokens = sum(t.get("input_tokens", 0) for t in tests)
        total_output_tokens = sum(t.get("output_tokens", 0) for t in tests)
        total_tokens = total_input_tokens + total_output_tokens

        latencies = [t.get("latency_ms", 0) for t in tests if t.get("latency_ms", 0) > 0]
        avg_latency = sum(latencies) / len(latencies) if latencies else 0

        # Success rate = follows_instructions / total (more meaningful than just success)
        success_rate = round((follows_instructions / total_tests) * 100, 1) if total_tests > 0 else 0

        # Most common formatting style
        formats = [t.get("formatting_style", "unknown") for t in tests if t.get("formatting_style")]
        benchmark_format = max(set(formats), key=formats.count) if formats else "unknown"

        # Tier from the first test
        tier = tests[0].get("model_tier", "unknown")

        # Profile data
        profile = profiles.get(model_id, {})

        # Cost data from snapshot — match by model_id
        model_cost_info = {}
        for m in by_model:
            # Normalize: cost data uses model_id without the "openrouter/" prefix in some cases
            cost_model_id = m.get("model_id", "")
            if cost_model_id == model_id or cost_model_id.endswith(model_id.split("/")[-1]):
                model_cost_info = m
                break

        total_cost = model_cost_info.get("cost", 0)
        cost_tokens = model_cost_info.get("tokens", 0)
        avg_cost = round(total_cost / max(total_tokens, 1), 8)

        # Cost per 1K tokens from cost data
        cost_per_1k = model_cost_info.get("cost_per_1k_tokens", 0)

        # Recommendations
        best_for = profile.get("best_for", [])
        avoid_for = profile.get("avoid_for", [])
        preferred_format = profile.get("preferred_format", benchmark_format)

        recommendation = generate_recommendation({
            "avg_cost": avg_cost,
            "avg_latency_ms": avg_latency,
            "success_rate": success_rate,
            "tier": tier,
            "benchmark_format": benchmark_format,
        })

        entry = {
            "model_id": model_id,
            "tier": tier,
            "total_input_tokens": total_input_tokens,
            "total_output_tokens": total_output_tokens,
            "total_tokens": total_tokens,
            "avg_input_tokens": round(total_input_tokens / max(total_tests, 1), 1),
            "avg_output_tokens": round(total_output_tokens / max(total_tests, 1), 1),
            "total_cost": round(total_cost, 6),
            "avg_cost": round(avg_cost, 8),
            "cost_per_1k_tokens": cost_per_1k,
            "avg_latency_ms": round(avg_latency, 1),
            "success_rate": success_rate,
            "follows_instructions_pct": round((follows_instructions / total_tests) * 100, 1) if total_tests > 0 else 0,
            "total_tests": total_tests,
            "successful_tests": successful,
            "benchmark_format": benchmark_format,
            "preferred_format": preferred_format,
            "best_for": best_for,
            "avoid_for": avoid_for,
            "recommendation": recommendation,
        }
        model_metrics.append(entry)

    # Step 6: Write output
    output = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "total_models": len(model_metrics),
        "models": model_metrics,
        "summary": {
            "total_tokens_benchmarked": sum(m["total_tokens"] for m in model_metrics),
            "total_cost_tracked": round(sum(m["total_cost"] for m in model_metrics), 6),
            "avg_success_rate": round(
                sum(m["success_rate"] for m in model_metrics) / max(len(model_metrics), 1), 1
            ),
            "tiers": list(dict.fromkeys(m["tier"] for m in model_metrics)),
        }
    }

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_FILE.write_text(json.dumps(output, indent=2))
    log(f"Written: {OUTPUT_FILE} ({len(json.dumps(output))} bytes, {len(model_metrics)} models)")

    # Step 7: Sync to controller
    try:
        cmd = [
            "ssh", "-i", str(Path.home() / ".ssh" / "controller-key"),
            "-o", "ConnectTimeout=10", "-o", "StrictHostKeyChecking=no",
            "hermes-node@localhost",
            "cat > ~/.hermes/dashboard/data/model_metrics.json",
        ]
        proc = subprocess.run(
            cmd, input=OUTPUT_FILE.read_bytes(),
            capture_output=True, timeout=30,
        )
        if proc.returncode == 0:
            log("Synced to controller: OK")
        else:
            log(f"Controller sync failed: {proc.stderr.decode()[:200]}")
    except Exception as e:
        log(f"Controller sync error: {e}")

    log("Model metrics bridge completed")


if __name__ == "__main__":
    main()