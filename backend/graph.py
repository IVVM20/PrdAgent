from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver
from .schemas import PRDGeneratorState, DiagramValidationStatus
from .nodes import (
    inception_node,
    blueprint_node,
    research_node,
    drafting_node,
    diagrammer_node,
    linter_node,
    compiler_node,
    impact_analysis_node
)

def check_diagram_status(state: PRDGeneratorState):
    """Conditional edge router for the Mermaid Validation Loop."""
    doc = state.get("hld_document")
    if not doc:
        return "compile"
    
    has_errors = any(
        b.validation_status == DiagramValidationStatus.SYNTAX_ERROR 
        for s in doc.sections 
        for b in s.blocks
    )
    if has_errors and state.get("diagram_retries", 0) < 3:
        return "retry"
    return "compile"

def check_drafting_status(state: PRDGeneratorState):
    """Conditional edge router for incremental drafting."""
    if not state.get("blueprint"):
        return "diagrammer"
    flattened_blocks = [b for c in state["blueprint"].chapters for b in c.required_blocks]
    if state.get("current_block_index", 0) >= len(flattened_blocks):
        return "diagrammer"
    return "drafting"

def build_graph():
    workflow = StateGraph(PRDGeneratorState)
    
    # Add all nodes
    workflow.add_node("inception", inception_node)
    workflow.add_node("blueprint", blueprint_node)
    workflow.add_node("research", research_node)
    workflow.add_node("drafting", drafting_node)
    workflow.add_node("diagrammer", diagrammer_node)
    workflow.add_node("linter", linter_node)
    workflow.add_node("compiler", compiler_node)
    workflow.add_node("impact_analysis", impact_analysis_node)
    
    # Define the standard execution flow
    workflow.set_entry_point("inception")
    workflow.add_edge("inception", "blueprint")
    workflow.add_edge("blueprint", "research")
    workflow.add_edge("research", "drafting")
    
    # The Drafting Loop Edge
    workflow.add_conditional_edges(
        "drafting",
        check_drafting_status,
        {"drafting": "drafting", "diagrammer": "diagrammer"}
    )
    
    workflow.add_edge("diagrammer", "linter")
    
    # The Validation Loop Edge
    workflow.add_conditional_edges(
        "linter", 
        check_diagram_status, 
        {"retry": "diagrammer", "compile": "compiler"}
    )
    
    # The Blast Radius Edge (Graph awaits here until a review is submitted)
    workflow.add_edge("impact_analysis", "research")
    
    # End node after compilation
    workflow.add_edge("compiler", END)
    
    # Use memory saver to maintain thread history for review cycles
    memory = MemorySaver()
    app = workflow.compile(checkpointer=memory)
    
    return app

app = build_graph()
