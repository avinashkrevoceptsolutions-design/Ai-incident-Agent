from app.graphs.IncidentState import IncidentState
from app.services.llm import llm


async def root_cause_agent( state: IncidentState):


    evidence = f"""

{state["log_analysis"]}

{state["knowledge_analysis"]}

{state["code_analysis"]}


{state["code_context"]}
"""

    prompt = f"""
You are an expert Software Engineering
    
Your job is to determine the most likely
root cause of the software incident.

Incident:
   
Title:
{state["title"]}
 
Description:
{state["description"]}

Severity:
{state["severity"]}

Service:
{state["service"]}

Environment:
{state["environment"]}


Investigation Evidence:

{evidence}


Analyze the evidence carefully.

Determine:

1. Most likely root cause.
2. Technical explanation.
3. Evidence supporting the root cause.
4. Evidence that is uncertain or missing.
5. Confidence level: HIGH, MEDIUM, or LOW.
6. Alternative possible causes if the evidence
   is insufficient.


Important rules:

- Do not invent evidence.
- Do not invent source code.
- Do not claim a fix has been implemented.
- Do not assume information that is not provided.
- Clearly distinguish facts from assumptions.
- Prefer evidence from logs and source code.
- Company knowledge should be used as supporting context.
- If evidence is insufficient, say so.
- Do not propose a code change yet.
- Do not modify GitHub.       
"""

    response = await llm.ainvoke(prompt)

    analysis = response.content

    return {
        "root_cause": analysis,
        "root_cause_confidence": "UNKNOWN",
        "root_cause_evidence": evidence,
        "status": "root_cause_identified",
    }