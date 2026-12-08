from typing import TypedDict, List, Dict, Optional


class FeatureState(TypedDict):

  
    feature_id: str
    project_name: str

    feature_request: str

    feature_summary: str

    functional_requirements: List[str]

    acceptance_criteria: List[str]

 
    codebase_analysis: str

    relevant_files: List[str]

    implementation_plan: str

    files_to_create: List[str]

    files_to_modify: List[str]

    files_to_delete: List[str]

    code_changes: Dict[str, str]

    implementation_summary: str

    approval_status: str

    approval_reason: str

    branch_name: str

    commit_id: str

    pull_request_url: str

    testing_plan: str

    test_results: str

    test_status: str

    test_failures: str

    status: str

    error: Optional[str]