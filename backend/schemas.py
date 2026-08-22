from __future__ import annotations
from enum import Enum
from typing import List, Optional, Dict, TypedDict
from pydantic import BaseModel, Field

# --- Phase 1: Inception Grounding ---
class POCSpikeFinding(BaseModel):
    area_tested: str
    verdict: str
    recommended_path: str

class InceptionSeed(BaseModel):
    project_name: str
    problem_statement: str
    asrs: List[str] = Field(description="Architecturally Significant Requirements")
    hard_constraints: List[str]
    poc_findings: List[POCSpikeFinding] = Field(default_factory=list)

# --- Phase 2: Document Blueprint ---
class BlockSpecification(BaseModel):
    block_id: str
    block_type: str = Field(description="'markdown' | 'adr' | 'diagram' | 'table'")
    intent: str
    diagram_type: Optional[str] = None

class SectionBlueprint(BaseModel):
    section_id: str
    title: str
    required_blocks: List[BlockSpecification]

class DocumentBlueprint(BaseModel):
    chapters: List[SectionBlueprint]

# --- Phase 3: The Live AST Document ---
class DiagramValidationStatus(str, Enum):
    PENDING = "pending"
    VALID = "valid"
    SYNTAX_ERROR = "syntax_error"

class ContentBlock(BaseModel):
    block_id: str
    block_type: str
    intent: Optional[str] = None
    text_payload: Optional[str] = None
    mermaid_code: Optional[str] = None
    validation_status: DiagramValidationStatus = DiagramValidationStatus.PENDING
    validation_error: Optional[str] = None
    image_path: Optional[str] = None

class HLDSection(BaseModel):
    section_id: str
    title: str
    blocks: List[ContentBlock] = Field(default_factory=list)

class HLDDocument(BaseModel):
    title: str
    sections: List[HLDSection] = Field(default_factory=list)

# --- Phase 4: User Review & Blast Radius ---
class UserReview(BaseModel):
    target_id: str
    comment: str

class ImpactReport(BaseModel):
    global_constraints_added: List[str]
    invalidated_block_ids: List[str]
    new_research_queries: List[str]

# --- LangGraph State ---
class PRDGeneratorState(TypedDict):
    raw_input: str
    user_reviews: Optional[List[UserReview]]
    inception_seed: Optional[InceptionSeed]
    blueprint: Optional[DocumentBlueprint]
    research_cache: Dict[str, str]
    hld_document: Optional[HLDDocument]
    diagram_retries: int
    final_markdown: str
    invalidated_blocks: List[str]
    template_id: str
    
    # Confluence Tracking
    confluence_space: Optional[str]
    confluence_api_token: Optional[str]
    confluence_domain: Optional[str]
    confluence_email: Optional[str]
    confluence_page_id: Optional[str]
    current_block_index: int
