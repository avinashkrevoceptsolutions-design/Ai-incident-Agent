from langgraph.types import interrupt

from app.graphs.IncidentState import IncidentState


def approval_agent(state: IncidentState):

    approval_request = {
        "type": "incident_fix_approval",
        "incident_id": state["incident_id"],
        "title": state["title"],
        "severity": state["severity"],
        "service": state["service"],

        "root_cause": state["root_cause"],

        "proposed_fix": state["proposed_fix"],

        "files_to_modify": state["files_to_modify"],

        "fix_reason": state["fix_reason"],

        "fix_risk": state["fix_risk"],

        "testing_plan": state["testing_plan"],

        "message": (
            "A human engineer must approve this "
            "proposed fix before implementation."
        ),
    }

    decision = interrupt(approval_request)

    if decision == "approve":

        return {
            "approval_status": "APPROVED",
            "approval_feedback": "",
            "status": "fix_approved",
        }

    if decision == "reject":

        return {
            "approval_status": "REJECTED",
            "approval_feedback": "",
            "status": "fix_rejected",
        }

    return {
        "approval_status": "REJECTED",
        "approval_feedback": "Invalid approval decision.",
        "status": "fix_rejected",
    }