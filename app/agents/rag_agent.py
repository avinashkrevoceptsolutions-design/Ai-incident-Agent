from app.graphs.IncidentState import IncidentState
from app.services.qdrant_service import search_knowledge
from app.services.llm import llm


async def rag_agent(state: IncidentState):

    query = f"""
    Incident:
    {state["title"]}

    Description:
    {state["description"]}

    Log Analysis:
    {state["log_analysis"]}
    """

    documents = search_knowledge(
        query=query,
        k=4
    )

    knowledge_text = "\n\n".join(
        [
            f"Source: {doc.metadata.get('source')}\n"
            f"{doc.page_content}"
            for doc in documents
        ]
    )

    prompt = f"""
You are a Software Engineering Knowledge Agent.

Analyze the incident using ONLY the retrieved
company knowledge below.

Incident:
{state["title"]}

Description:
{state["description"]}

Log Analysis:               
{state["log_analysis"]}

Retrieved Company Knowledge:
{knowledge_text}

Return no more than 4 concise bullets and 80 words total. Include only guidance
that directly applies to this incident:
- Relevant procedure or rule, with its source document.
- The specific action it recommends for this error.
- A possible cause only if the retrieved text supports it.
- If the retrieved documents do not help resolve the issue, say "No directly
    applicable company guidance found."

Do not repeat the incident or log analysis, add generic advice, or invent
company policies or information and do not make up information so that it does not mislead also make it efficient and effective.
"""

    response = await llm.ainvoke(prompt)

    return {
        "knowledge": knowledge_text,
        "knowledge_analysis": response.content,
        "status": "knowledge_analyzed"
    }