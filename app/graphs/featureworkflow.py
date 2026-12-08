
from langgraph.graph import (
    StateGraph,
    START,
    END,
)
from langgraph.checkpoint.memory import MemorySaver

from app.states.feature_state import FeatureState
from app.graphs.feature_nodes import (
    create_project_analyzer_node,
    create_feature_planner_node,
    create_feature_branch_node,
    create_implementation_node,
    create_human_review_node,
    create_testing_node,
    create_pr_node,
)


def route_after_review(state: FeatureState):
    if state.get("approval_status") == "APPROVED":
        return "feature_branch_node"
    return END


def initialize_feature( state: FeatureState,) -> FeatureState:

    return {
        **state,
        "status": "INITIALIZED",
    }
   
                                                                                                                    
def build_feature_graph():

    graph = StateGraph(
        FeatureState
    )


    graph.add_node("initialize_feature",initialize_feature,)

    project_analyzer = (create_project_analyzer_node())

    graph.add_node("project_analyzer",project_analyzer,)

    feature_planner = ( create_feature_planner_node())

    graph.add_node( "feature_planner", feature_planner,)

    implementation_node = create_implementation_node()
    graph.add_node("implementation_node", implementation_node)

    feature_branch_node = create_feature_branch_node()
    graph.add_node("feature_branch_node", feature_branch_node)

    human_review_node = create_human_review_node()
    graph.add_node("human_review", human_review_node)

    testing_node = create_testing_node()
    graph.add_node("testing_node", testing_node)

    pr_node = create_pr_node()
    graph.add_node("pr_node", pr_node)



    graph.add_edge(START,"initialize_feature",)

    graph.add_edge("initialize_feature","project_analyzer",)
    graph.add_edge("project_analyzer", "feature_planner")

    graph.add_edge("feature_planner", "human_review")
    graph.add_conditional_edges(
        "human_review",
        route_after_review,
        {
            "feature_branch_node": "feature_branch_node",
            END: END,
        }
    )

    graph.add_edge("feature_branch_node", "implementation_node")
    graph.add_edge("implementation_node", "pr_node")

    graph.add_edge("pr_node", "testing_node")
    graph.add_edge("testing_node", END)

    checkpointer = MemorySaver()
    return graph.compile(checkpointer=checkpointer)


feature_graph = build_feature_graph()

