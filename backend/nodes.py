import json
import os
import logging
import langchain
langchain.debug = True

logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)

from langchain_openai import ChatOpenAI
from gpt_researcher import GPTResearcher
from pydantic import BaseModel
from .schemas import (
    PRDGeneratorState,
    InceptionSeed,
    DocumentBlueprint,
    HLDDocument,
    HLDSection,
    ContentBlock,
    DiagramValidationStatus,
    ImpactReport
)

# Initialize LLM (DeepSeek via OpenRouter)
llm = ChatOpenAI(
    model=os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-chat"), 
    api_key=os.environ.get("OPENROUTER_API_KEY", "dummy"),
    base_url="https://openrouter.ai/api/v1",
    temperature=0.1
)

class ResearchQueries(BaseModel):
    queries: list[str]

def inception_node(state: PRDGeneratorState):
    """Parses raw input into a structured Seed of Truth."""
    logger.info(f"Starting Inception Phase for input: {state['raw_input']}")
    prompt = f"Extract the core architecture seed, constraints, and POC spikes from: {state['raw_input']}"
    seed = llm.with_structured_output(InceptionSeed).invoke(prompt)
    logger.info(f"Inception Phase Complete: Recognized project '{seed.project_name}'")
    return {"inception_seed": seed, "invalidated_blocks": []}

def blueprint_node(state: PRDGeneratorState):
    """Designs the document structure based on the Seed."""
    logger.info(f"Starting Blueprint Phase for '{state['inception_seed'].project_name}'.")
    
    if state.get("is_demo"):
        logger.info("DEMO MODE: Hardcoding a very short blueprint to prevent LLM hallucinations.")
        blueprint = DocumentBlueprint(
            chapters=[
                SectionBlueprint(
                    section_id="overview",
                    title="System Architecture Overview",
                    required_blocks=[
                        BlockSpecification(
                            block_id="text_1",
                            block_type="markdown",
                            intent="Describe the serverless AWS components (API Gateway, Lambda, DynamoDB, S3) and how they fit together."
                        ),
                        BlockSpecification(
                            block_id="diagram_1",
                            block_type="diagram",
                            intent="A flowchart showing the request path from User -> API Gateway -> Lambda -> DynamoDB."
                        )
                    ]
                )
            ]
        )
        return {"blueprint": blueprint, "research_cache": {}}

    prompt = f"""
    Create an HLD document blueprint for {state['inception_seed'].project_name}. 
    Define exact sections and block types.
    IMPORTANT: You must output ONLY a valid JSON object matching the requested schema.
    """
    blueprint = llm.with_structured_output(DocumentBlueprint).invoke(prompt)
    logger.info(f"Blueprint Phase Complete: Designed {len(blueprint.chapters)} chapters.")
    return {"blueprint": blueprint, "research_cache": {}}

async def research_node(state: PRDGeneratorState):
    """Pass-through node. Research is now handled Just-In-Time inside the drafting node."""
    cache = state.get("research_cache", {})
    return {"research_cache": cache}

async def drafting_node(state: PRDGeneratorState):
    """Drafts text sequentially with Just-In-Time targeted web research."""
    from pydantic import BaseModel
    blueprint = state["blueprint"]
    cache = state["research_cache"]
    seed = state["inception_seed"]
    invalidated = state.get("invalidated_blocks", [])
    hld_doc = state.get("hld_document") or HLDDocument(title=seed.project_name, sections=[])
    
    global_context = (
        f"Project: {seed.project_name}\n"
        f"Problem Statement: {seed.problem_statement}\n"
        f"Constraints: {', '.join(seed.hard_constraints)}\n"
    )

    if not hld_doc.sections:
        accumulated_document = ""
        logger.info(f"Starting Drafting Phase for {len(blueprint.chapters)} chapters...")
        for sec_bp in blueprint.chapters:
            logger.info(f"Drafting Section: {sec_bp.title}")
            section = HLDSection(section_id=sec_bp.section_id, title=sec_bp.title)
            accumulated_document += f"\n## {sec_bp.title}\n"
            
            for idx, block_bp in enumerate(sec_bp.required_blocks):
                logger.info(f"  -> Drafting Block {idx+1}/{len(sec_bp.required_blocks)}: {block_bp.intent}")
                if block_bp.block_type == "diagram":
                    section.blocks.append(ContentBlock(block_id=block_bp.block_id, block_type="diagram", intent=block_bp.intent))
                    accumulated_document += f"[Diagram placeholder: {block_bp.intent}]\n"
                    logger.info("  -> Placeholder inserted for diagram.")
                    continue
                
                # --- JUST-IN-TIME RESEARCH ---
                block_cache = ""
                if state.get("is_demo"):
                    logger.info("  -> DEMO MODE: Skipping research to save time.")
                else:
                    research_prompt = f"""
                    You are writing the next block for the section '{sec_bp.title}'.
                    Intent for this block: {block_bp.intent}
                    
                    Global Context:
                    {global_context}
                    
                    Generate a list of 0 to 2 highly targeted web search queries that you need to search on Brave to double-check best practices or technical limits before writing this block.
                    If you already know exactly what to write and don't need to search the web, return an empty list [].
                    """
                    logger.info("  -> Determining required research...")
                    try:
                        q_res = await llm.with_structured_output(ResearchQueries).ainvoke(research_prompt)
                        queries_to_run = q_res.queries
                    except Exception as e:
                        logger.warning(f"  -> Failed to generate research questions: {e}. Skipping research for this block.")
                        queries_to_run = []
                    
                    for q in queries_to_run:
                        if q not in cache:
                            logger.info(f"  -> Running Search: '{q}'")
                            try:
                                researcher = GPTResearcher(query=q, report_type="research_report")
                                await researcher.conduct_research()
                                report = await researcher.write_report()
                                cache[q] = report
                            except Exception as e:
                                logger.error(f"  -> Search failed: {e}")
                        block_cache += f"\nResearch Context for '{q}':\n{cache.get(q, 'N/A')}\n"
                
                # --- DRAFTING ---
                prompt = (
                    f"Global Context:\n{global_context}\n\n"
                    f"Targeted Research Gathered:\n{block_cache}\n\n"
                    f"Document Written So Far:\n{accumulated_document}\n\n"
                    f"Instruction: You are writing the next block for the section '{sec_bp.title}'.\n"
                    f"Intent for this block: {block_bp.intent}\n"
                    f"Write ONLY the Markdown content for this specific block. Make sure it flows naturally from the previous text."
                )
                
                resp = await llm.ainvoke(prompt)
                content = resp.content
                section.blocks.append(ContentBlock(block_id=block_bp.block_id, block_type=block_bp.block_type, text_payload=content))
                accumulated_document += f"{content}\n"
                logger.info("  -> Block content generated successfully.")
                
            hld_doc.sections.append(section)
        logger.info("Drafting Phase Complete.")
    else:
        # Rewrites
        for section in hld_doc.sections:
            for block in section.blocks:
                if block.block_id in invalidated and block.block_type != "diagram":
                    prompt = (
                        f"Global Context:\n{global_context}\n\n"
                        f"Instruction: Rewrite this specific block based on recent review feedback.\n"
                        f"Old Content: {block.text_payload}\n"
                        f"Provide ONLY the updated Markdown content."
                    )
                    resp = await llm.ainvoke(prompt)
                    block.text_payload = resp.content
                    
    return {"hld_document": hld_doc, "diagram_retries": 0, "research_cache": cache}

async def diagrammer_node(state: PRDGeneratorState):
    import asyncio
    """Finds empty or invalidated diagram blocks and generates Mermaid syntax."""
    doc = state["hld_document"]
    invalidated = state.get("invalidated_blocks", [])
    
    async def process_diagram(section, block):
        is_new_or_invalid = block.validation_status != DiagramValidationStatus.VALID
        is_targeted_for_rewrite = block.block_id in invalidated
        
        if block.block_type == "diagram" and (is_new_or_invalid or is_targeted_for_rewrite):
            error_ctx = f"The previous attempt failed with this error: {block.validation_error}. Fix the syntax." if block.validation_error else ""
            
            # Gather context from the section's text blocks so the LLM knows what to draw
            section_context = "\n".join([b.text_payload for b in section.blocks if b.text_payload])
            
            prompt = f"""
            Generate a Mermaid diagram for section '{section.title}'.
            
            DIAGRAM INTENT (What you must draw):
            {block.intent}
            
            Here is the text content of this section for context:
            {section_context}
            
            Based on this text and the exact diagram intent, draw an accurate technical architecture diagram.
            {error_ctx}
            
            CRITICAL INSTRUCTION: You must output ONLY the raw Mermaid diagram syntax. Do not include markdown code blocks (e.g. ```mermaid). Do not include ANY conversational text, explanations, or greetings before or after the code.
            """
            
            resp = await llm.ainvoke(prompt)
            raw_content = resp.content
            if "</think>" in raw_content:
                raw_content = raw_content.split("</think>")[-1]
                
            code = raw_content.replace("```mermaid", "").replace("```", "").strip()
            block.mermaid_code = code
            block.validation_status = DiagramValidationStatus.PENDING
            
    tasks = []
    for section in doc.sections:
        for block in section.blocks:
            tasks.append(process_diagram(section, block))
            
    if tasks:
        await asyncio.gather(*tasks)
                
    return {"hld_document": doc, "diagram_retries": state.get("diagram_retries", 0) + 1}

import subprocess
import tempfile
import os

def linter_node(state: PRDGeneratorState):
    """Validates Mermaid syntax by attempting to compile it with mermaid-cli. Routes back to Diagrammer if errors exist."""
    doc = state["hld_document"]
    
    for section in doc.sections:
        for block in section.blocks:
            if block.block_type == "diagram" and block.validation_status == DiagramValidationStatus.PENDING:
                code = block.mermaid_code or ""
                if not code.strip():
                    block.validation_status = DiagramValidationStatus.SYNTAX_ERROR
                    block.validation_error = "Code block was empty."
                    continue
                    
                # Write to temp file and attempt compile
                with tempfile.NamedTemporaryFile(mode='w', suffix='.mmd', delete=False) as f_in:
                    f_in.write(code)
                    temp_in_path = f_in.name
                
                temp_out_path = temp_in_path + ".svg"
                
                try:
                    # PUPPETEER_EXECUTABLE_PATH is needed if running as root without sandbox
                    env = os.environ.copy()
                    env["PUPPETEER_SKIP_CHROMIUM_DOWNLOAD"] = "true"
                    
                    # Call mmdc with puppeteer sandbox disabled
                    cmd = [
                        "mmdc", 
                        "-i", temp_in_path, 
                        "-o", temp_out_path,
                        "-p", "/usr/bin/chromium",
                        "--puppeteerConfigFile", "/app/backend/puppeteer-config.json"
                    ]
                    
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
                    
                    if result.returncode == 0:
                        block.validation_status = DiagramValidationStatus.VALID
                        block.validation_error = None
                    else:
                        block.validation_status = DiagramValidationStatus.SYNTAX_ERROR
                        # Truncate the error message so we don't overwhelm the LLM
                        block.validation_error = f"Mermaid CLI Error:\n{result.stderr.strip()[:500]}"
                except subprocess.TimeoutExpired:
                    block.validation_status = DiagramValidationStatus.SYNTAX_ERROR
                    block.validation_error = "Compilation timed out. The diagram might be too complex or have an infinite loop."
                except Exception as e:
                    block.validation_status = DiagramValidationStatus.SYNTAX_ERROR
                    block.validation_error = f"System Error running compiler: {e}"
                finally:
                    # Cleanup
                    if os.path.exists(temp_in_path):
                        os.remove(temp_in_path)
                    if os.path.exists(temp_out_path):
                        os.remove(temp_out_path)
                    
    return {"hld_document": doc}

def compiler_node(state: PRDGeneratorState):
    """Serializes the fully validated AST into a single Markdown document."""
    doc = state["hld_document"]
    markdown_lines = [f"# {doc.title}\n"]
    for section in doc.sections:
        markdown_lines.append(f"## {section.title}\n")
        for block in section.blocks:
            if block.block_type == "diagram":
                markdown_lines.append(f"```mermaid\n{block.mermaid_code}\n```\n")
            else:
                markdown_lines.append(f"{block.text_payload}\n")
                
    return {"final_markdown": "\n".join(markdown_lines), "invalidated_blocks": []}

def impact_analysis_node(state: PRDGeneratorState):
    """Calculates the logical blast radius of a user's review to trigger targeted rewrites."""
    reviews = state["user_reviews"]
    blueprint = state["blueprint"]
    
    prompt = f"""
    Analyze the blast radius of this user feedback: {reviews}
    Current Document Blueprint: {blueprint.model_dump_json()}
    Return a list of EVERY block_id that is no longer logically sound and must be regenerated.
    """
    impact = llm.with_structured_output(ImpactReport).invoke(prompt)
    
    if impact.new_research_queries:
        if blueprint.chapters and blueprint.chapters[0].required_blocks:
            blueprint.chapters[0].required_blocks[0].research_questions.extend(impact.new_research_queries)
    
    return {"invalidated_blocks": impact.invalidated_block_ids, "blueprint": blueprint}
