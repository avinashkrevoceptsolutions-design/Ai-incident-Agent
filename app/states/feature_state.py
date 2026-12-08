from typing import TypedDict, List, Dict, Optional


class FeatureState(TypedDict, total=False):

    # Feature identification
    feature_id: str
    project_name: str
    service: str
    repository: str

    # User request
    feature_request: str

    # Requirement analysis
    feature_summary: str
    functional_requirements: List[str]
    acceptance_criteria: List[str]

    # Codebase analysis
    codebase_analysis: str
    relevant_files: List[str]
    project_structure: List[str]
    project_analysis: str
    technologies: List[str]
    architecture: str
    base_branch: str

    # Feature planning
    implementation_plan: str
    files_to_create: List[str]
    files_to_modify: List[str]
    files_to_delete: List[str]

    # Implementation
    code_changes: Dict[str, str]
    implementation_summary: str

    # Human approval
    approval_status: str
    approval_reason: str

    # GitHub
    branch_name: str
    commit_id: str
    pull_request_number: int
    pull_request_url: str

    # Testing
    testing_plan: str
    test_results: str
    test_status: str
    test_failures: str
    test_run_id: str
    test_summary: str
    test_logs: str
    test_attempt: int
    max_test_attempts: int

    # Final status
    status: str
    error: Optional[str]
