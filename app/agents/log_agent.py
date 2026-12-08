
import os
import re
from datetime import datetime, timedelta

from dotenv import load_dotenv

from app.graphs.IncidentState import IncidentState
from app.services.llm import llm


load_dotenv()


IMPORTANT_LOG_PATTERNS = (
    "ERROR",
    "EXCEPTION",
    "TRACEBACK",
    "CRITICAL",
    "WARNING",
    "429",
    "500",
    "502",
    "503",
    "TIMEOUT",
    "FAILED",
)

STOP_WORDS = {
    "about", "after", "also", "because", "from", "have", "into",
    "issue", "that", "the", "this", "with", "would",
}


def parse_log_timestamp(line: str):
    """Best-effort parsing of common timestamp formats in log lines."""

    timestamp_patterns = [
        "%Y-%m-%d %H:%M:%S,%f",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S.%f",
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%dT%H:%M:%S%z",
    ]

    match = re.search(
        r"(\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}:\d{2}(?:[.,]\d+)??(?:Z|[+-]\d{2}:?\d{2})?)",
        line,
    )
    if not match:
        return None

    raw_ts = match.group(1)
    cleaned = raw_ts.replace("Z", "+0000") if raw_ts.endswith("Z") else raw_ts
    if "+0000" in cleaned and ":" not in cleaned[-5:]:
        cleaned = cleaned[:-5] + cleaned[-5:].replace("+0000", "+00:00")

    for fmt in timestamp_patterns:
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue

    try:
        return datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        return None


def filter_important_logs( logs: str, incident_text: str = "",) -> str:

    pattern = re.compile(
        "|".join(re.escape(value) for value in IMPORTANT_LOG_PATTERNS),
        re.IGNORECASE,
    )

    incident_terms = {
        term.lower()
        for term in re.findall(r"[a-zA-Z0-9_/-]{3,}", incident_text)
        if term.lower() not in STOP_WORDS
    }

    matched_lines = []
    timestamps = []

    for line in logs.splitlines():
        if not pattern.search(line):
            continue

        if incident_terms and not any(term in line.lower() for term in incident_terms):
            continue

        matched_lines.append(line)
        timestamp = parse_log_timestamp(line)
        if timestamp is not None:
            timestamps.append(timestamp)

    if not matched_lines:
        return "No log entry directly related to this application incident was found."

    if timestamps:
        newest_timestamp = max(timestamps)
        cutoff = newest_timestamp - timedelta(hours=24)
        
        recent_lines = []
        for line in matched_lines:
            timestamp = parse_log_timestamp(line)
            if timestamp is None:
                continue
            if timestamp >= cutoff:
                recent_lines.append(line)

        if recent_lines:
            return "\n".join(recent_lines)

        return "No log entry directly related to this application incident was found in the last 24 hours."

    return "\n".join(matched_lines)


def read_logs(incident_text: str = "") -> str:

    log_path = os.getenv("INCIDENT_LOG_PATH")

    if not log_path:
        raise ValueError(
            "INCIDENT_LOG_PATH is not configured"
        )

    if not os.path.exists(log_path):
        return "No log file found."

    with open(
        log_path,
        "r",
        encoding="utf-8"
    ) as file:

        logs = file.read()

    return filter_important_logs(logs, incident_text)


async def log_agent(state: IncidentState):



    incident_text = " ".join(
        (
            state["title"],
            state["description"],
            state["service"],
            state["environment"],
        )
    )
    logs = read_logs(incident_text)


    prompt = f"""
You are a Software Incident Log Analysis Agent.

Analyze only the application issue directly related to this incident.

Incident:
{state["title"]}

Description:
{state["description"]}

Severity:             
{state["severity"]}

Service:
{state["service"]}

Environment:
{state["environment"]}

Application Logs:
{logs}

Return no more than 5 concise bullets and 100 words total:
- Error: the directly related error and affected component or endpoint.
- Evidence: quote only the decisive log line or exception.
- Cause: state a cause only when the logs support it; otherwise say "Not established".
- Impact: include only a directly supported impact.
- Next action: give the single most useful check or fix supported by the evidence.

Ignore unrelated historical errors, infrastructure noise, and failures from
other services. Do not list Qdrant, Groq, Anthropic, or other external-service
errors unless they are directly connected to the incident described above.
if there is no relevent error in the logs, say so and name the specific log evidence needed next. Do not invent any errors that are not present in the logs.
Do not repeat the incident description or add general advice. If no relevant
error is present, say so and name the specific log evidence needed next. Do not
invent 7 that is not present in the logs.
"""

    response = await llm.ainvoke(prompt)
                             
    log_analysis = response.content

    return {
        "logs": logs,
        "log_analysis": log_analysis,
        "status": "logs_analyzed"
    }
