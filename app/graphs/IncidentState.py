
from typing import TypedDict


class IncidentState(TypedDict):

    
    incident_id: str
    title: str
    description: str
    severity: str
    service: str
    environment: str

    logs: str
    log_analysis: str

    knowledge: str
    knowledge_analysis: str


    code_context: str
    code_analysis: str

    root_cause: str
    root_cause_confidence: str
    root_cause_evidence: str

    proposed_fix: str
    files_to_modify: str
    fix_reason: str
    fix_risk: str
    testing_plan: str

    approval_status: str
    approval_feedback: str

    code_changes: list[dict]
    github_branch: str
    github_commit_sha: str
    github_pr_number: int
    github_pr_url: str

    
    test_status: str
    test_run_id: str
    test_summary: str
    test_logs: str
    test_failures: str
    test_attempt: int
    max_test_attempts: int


    jira_ticket: str
    jira_status: str
    jira_issue_key: str | None
    jira_url: str | None
    jira_error: str | None
    
    incident_status: str

    final_report: str

    status: str
