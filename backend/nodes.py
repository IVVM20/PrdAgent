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
    SectionBlueprint,
    BlockSpecification,
    HLDDocument,
    HLDSection,
    ContentBlock,
    DiagramValidationStatus,
    ImpactAnalysis
)

# Initialize LLM (DeepSeek via OpenRouter)
llm = ChatOpenAI(
    model=os.environ.get("OPENROUTER_MODEL", "deepseek/deepseek-chat"), 
    api_key=os.environ.get("OPENROUTER_API_KEY", "dummy"),
    base_url="https://openrouter.ai/api/v1",
    temperature=0.1
)

from .confluence import ConfluenceManager

def get_confluence(state: PRDGeneratorState) -> ConfluenceManager:
    if state.get("confluence_domain") and state.get("confluence_email") and state.get("confluence_api_token"):
        return ConfluenceManager(
            domain=state["confluence_domain"],
            email=state["confluence_email"],
            api_token=state["confluence_api_token"]
        )
    return None

def generate_status_table(current_phase: str, details: str) -> str:
    phases = ["Inception", "Blueprint", "Drafting", "Diagramming", "Validation", "Compilation"]
    
    html = '<table class="confluenceTable"><tbody>'
    html += '<tr><th class="confluenceTh">Phase</th><th class="confluenceTh">Status</th><th class="confluenceTh">Details</th></tr>'
    
    for phase in phases:
        if phase == current_phase:
            status_badge = '<ac:emoticon ac:name="warning" /> <strong>IN PROGRESS</strong>'
            row_details = details
        elif phases.index(phase) < phases.index(current_phase):
            status_badge = '<ac:emoticon ac:name="tick" /> DONE'
            row_details = "Completed successfully."
        else:
            status_badge = '<ac:emoticon ac:name="minus" /> PENDING'
            row_details = "Waiting in queue..."
            
        html += f'<tr><td class="confluenceTd"><strong>{phase}</strong></td><td class="confluenceTd">{status_badge}</td><td class="confluenceTd">{row_details}</td></tr>'
        
    html += '</tbody></table>'
    return html

class ResearchQueries(BaseModel):
    queries: list[str]

def inception_node(state: PRDGeneratorState):
    """Parses raw input into a structured Seed of Truth."""
    import json
    
    logger.info(f"Starting Inception Phase. Corpus length: {len(state['raw_input'])}")
    prompt = f"Extract the core architecture seed, constraints, and POC spikes from the following requirements corpus:\n\n{state['raw_input']}"
    
    try:
        seed = llm.with_structured_output(InceptionSeed).invoke(prompt)
    except Exception as e:
        logger.warning(f"Structured output failed ({e}), attempting raw JSON parse fallback...")
        # Fallback if deepseek wraps in markdown
        raw_resp = llm.invoke(prompt + "\n\nCRITICAL: OUTPUT ONLY RAW JSON. NO MARKDOWN. NO ```json")
        content = raw_resp.content.replace("```json", "").replace("```", "").strip()
        if "</think>" in content:
            content = content.split("</think>")[-1].strip()
        try:
            data = json.loads(content)
            seed = InceptionSeed(**data)
        except Exception as inner_e:
            logger.error(f"Fallback parse failed: {inner_e}. Using dummy seed.")
            seed = InceptionSeed(
                project_name="Untitled Project",
                problem_statement="Could not extract problem statement due to parsing error.",
                asrs=["Scalability"],
                hard_constraints=[],
                poc_findings=[]
            )
        
    logger.info(f"Inception Phase Complete: Recognized project '{seed.project_name}'")
    
    confluence_page_id = state.get("confluence_page_id")
    cfm = get_confluence(state)
    if cfm and not confluence_page_id:
        import time
        title = f"Architecture: {seed.project_name} ({int(time.time())})"
        state_html = generate_status_table("Blueprint", "Recognized project. Generating document structure...")
        confluence_page_id = cfm.create_page(space=state["confluence_space"], title=title, initial_html=state_html)
        logger.info(f"Created Confluence page ID: {confluence_page_id}")
    elif cfm and confluence_page_id:
        state_html = generate_status_table("Blueprint", "Resuming pipeline...")
        cfm.update_state_table(confluence_page_id, None, state_html)

    return {"inception_seed": seed, "invalidated_blocks": [], "confluence_page_id": confluence_page_id}

def blueprint_node(state: PRDGeneratorState):
    """Designs the document structure based on the Seed."""
    logger.info(f"Starting Blueprint Phase for '{state['inception_seed'].project_name}'. Template: {state.get('template_id')}")
    
    # 1. Base Blueprint generation based on template_id
    if state.get("template_id") == "demo" or state.get("is_demo"):
        logger.info("TEMPLATE [demo]: Using hardcoded short blueprint.")
        blueprint = DocumentBlueprint(
            chapters=[
                SectionBlueprint(
                    section_id="overview",
                    title="System Architecture Overview",
                    required_blocks=[
                        BlockSpecification(
                            block_id="text_1",
                            block_type="markdown",
                            intent="Describe the core components and how they fit together."
                        ),
                        BlockSpecification(
                            block_id="diagram_1",
                            block_type="diagram",
                            intent="A flowchart showing the request path."
                        )
                    ]
                )
            ]
        )
    else:
        logger.info("TEMPLATE [standard]: Calling LLM to dynamically author blueprint.")
        prompt = f"""
        Create an HLD document blueprint for {state['inception_seed'].project_name}. 
        Define exact sections and block types.
        IMPORTANT: You must output ONLY a valid JSON object matching the requested schema.
        """
        blueprint = llm.with_structured_output(DocumentBlueprint).invoke(prompt)

    # 2. Inject the Original Requirements block at the very beginning
    logger.info("Injecting Original Requirements chapter into blueprint...")
    original_reqs_chapter = SectionBlueprint(
        section_id="original_requirements",
        title="Original Requirements Context",
        required_blocks=[
            BlockSpecification(
                block_id="raw_requirements_block",
                block_type="markdown",
                intent="RAW_REQUIREMENTS"
            )
        ]
    )
    blueprint.chapters.insert(0, original_reqs_chapter)
    
    logger.info(f"Blueprint Phase Complete: Designed {len(blueprint.chapters)} chapters.")
    
    cfm = get_confluence(state)
    if cfm and state.get("confluence_page_id"):
        state_html = generate_status_table("Drafting", f"Blueprint created {len(blueprint.chapters)} chapters. Starting drafting Phase...")
        cfm.update_state_table(state["confluence_page_id"], None, state_html)
        
    return {"blueprint": blueprint, "research_cache": {}}

async def research_node(state: PRDGeneratorState):
    """Pass-through node. Research is now handled Just-In-Time inside the drafting node."""
    cache = state.get("research_cache", {})
    return {"research_cache": cache}

async def drafting_node(state: PRDGeneratorState):
    """Drafts text sequentially with Just-In-Time targeted web research, yielding after every block."""
    from pydantic import BaseModel
    import markdown
    
    blueprint = state["blueprint"]
    cache = state["research_cache"]
    seed = state["inception_seed"]
    invalidated = state.get("invalidated_blocks", [])
    hld_doc = state.get("hld_document") or HLDDocument(title=seed.project_name, sections=[])
    current_index = state.get("current_block_index", 0)
    
    global_context = (
        f"Project: {seed.project_name}\n"
        f"Problem Statement: {seed.problem_statement}\n"
        f"Constraints: {', '.join(seed.hard_constraints)}\n"
    )

    # Flatten blueprint to address blocks by index
    flattened = []
    for sec_bp in blueprint.chapters:
        for block_bp in sec_bp.required_blocks:
            flattened.append((sec_bp, block_bp))
            
    if current_index >= len(flattened):
        # Rewrites handling if not finished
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
        return {"hld_document": hld_doc, "diagram_retries": 0, "research_cache": cache, "current_block_index": current_index}
        
    sec_bp, block_bp = flattened[current_index]
    logger.info(f"Drafting Section: {sec_bp.title} | Block {current_index + 1}/{len(flattened)}")
    
    # Ensure section exists in doc
    section = next((s for s in hld_doc.sections if s.section_id == sec_bp.section_id), None)
    if not section:
        section = HLDSection(section_id=sec_bp.section_id, title=sec_bp.title)
        hld_doc.sections.append(section)
        
    # Reconstruct document so far for context
    accumulated_document = ""
    for sec in hld_doc.sections:
        accumulated_document += f"\n## {sec.title}\n"
        for b in sec.blocks:
            if b.text_payload:
                accumulated_document += f"{b.text_payload}\n"
            elif b.block_type == "diagram":
                accumulated_document += f"[Diagram placeholder: {b.intent}]\n"

    new_html_content = ""
    if block_bp.block_type == "diagram":
        logger.info("  -> Placeholder inserted for diagram.")
        section.blocks.append(ContentBlock(block_id=block_bp.block_id, block_type="diagram", intent=block_bp.intent))
        new_html_content = f"<p><em>[Diagram pending generation: {block_bp.intent}]</em></p>"
    elif block_bp.intent == "RAW_REQUIREMENTS":
        logger.info("  -> Injecting exact original markdown requirements.")
        content = f"```markdown\n{state.get('raw_input', 'No input provided.')}\n```"
        section.blocks.append(ContentBlock(block_id=block_bp.block_id, block_type=block_bp.block_type, text_payload=content))
        new_html_content = markdown.markdown(content)
        if len(section.blocks) == 1:
            new_html_content = f"<h2>{sec_bp.title}</h2>\n" + new_html_content
    else:
        # --- JUST-IN-TIME RESEARCH ---
        block_cache = ""
        if state.get("template_id") == "demo" or state.get("is_demo"):
            logger.info("  -> TEMPLATE [demo]: Skipping research to save time.")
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
            f"Write ONLY the Markdown content for this specific block. Make sure it flows naturally from the previous text.\n"
            f"CRITICAL INSTRUCTION: Do NOT write ANY Mermaid diagrams (```mermaid ... ```) inside this text block. Diagrams are handled in a completely separate node. Output ONLY markdown text."
        )
        
        resp = await llm.ainvoke(prompt)
        content = resp.content
        section.blocks.append(ContentBlock(block_id=block_bp.block_id, block_type=block_bp.block_type, text_payload=content))
        logger.info("  -> Block content generated successfully.")
        
        # Convert drafted markdown block to simple HTML to append to Confluence
        new_html_content = markdown.markdown(content)
        # If this is the first block of a new section, prepend the H2 header
        if len(section.blocks) == 1:
            new_html_content = f"<h2>{sec_bp.title}</h2>\n" + new_html_content

    # --- INCREMENTAL CONFLUENCE SYNC ---
    cfm = get_confluence(state)
    if cfm and state.get("confluence_page_id"):
        cfm.append_to_page(state["confluence_page_id"], None, new_html_content)
        
        state_html = generate_status_table(
            "Drafting", 
            f"Drafted block {current_index + 1} of {len(flattened)}.<br/>Currently drafting section: {sec_bp.title}"
        )
        if current_index + 1 == len(flattened):
             state_html = generate_status_table("Diagramming", "Drafting complete. Starting diagramming phase...")
             
        cfm.update_state_table(state["confluence_page_id"], None, state_html)

    return {"hld_document": hld_doc, "current_block_index": current_index + 1, "research_cache": cache}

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
            
            cfm = get_confluence(state)
            if cfm and state.get("confluence_page_id"):
                code_safe = code.replace('<', '&lt;').replace('>', '&gt;')
                code_macro = f'''
                <ac:structured-macro ac:name="code">
                  <ac:parameter ac:name="language">mermaid</ac:parameter>
                  <ac:plain-text-body><![CDATA[{code_safe}]]></ac:plain-text-body>
                </ac:structured-macro>
                <p><em>[Validating diagram image...]</em></p>
                '''
                cfm.append_to_page(state["confluence_page_id"], title=None, append_html=code_macro)
            
    tasks = []
    for section in doc.sections:
        for block in section.blocks:
            tasks.append(process_diagram(section, block))
            
    if tasks:
        await asyncio.gather(*tasks)
        
    cfm = get_confluence(state)
    if cfm and state.get("confluence_page_id"):
        state_html = generate_status_table("Validation", "Diagrams generated. Validating syntax with Mermaid compiler...")
        cfm.update_state_table(state["confluence_page_id"], None, state_html)
                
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
                    env["PUPPETEER_EXECUTABLE_PATH"] = "/usr/bin/chromium"
                    
                    # Call mmdc with puppeteer sandbox disabled
                    cmd = [
                        "mmdc", 
                        "-i", temp_in_path, 
                        "-o", temp_out_path,
                        "-p", "/usr/bin/chromium",
                        "--puppeteerConfigFile", "/app/backend/puppeteer-config.json"
                    ]
                    
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=15, env=env)
                    
                    if result.returncode == 0:
                        block.validation_status = DiagramValidationStatus.VALID
                        block.validation_error = None
                        block.image_path = temp_out_path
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
                    # Cleanup the input MMD file
                    if os.path.exists(temp_in_path):
                        os.remove(temp_in_path)
                    # Only delete the PNG if validation failed (if it succeeded, compiler_node will upload and delete it)
                    if block.validation_status != DiagramValidationStatus.VALID and os.path.exists(temp_out_path):
                        os.remove(temp_out_path)
                    
    return {"hld_document": doc}

async def reviewer_node(state: PRDGeneratorState):
    """Fetches comments from Confluence, analyzes impact, replies, and invalidates blocks."""
    logger.info("Starting Reviewer Phase...")
    cfm = get_confluence(state)
    page_id = state.get("confluence_page_id")
    if not cfm or not page_id:
        logger.warning("No Confluence connection for review.")
        return state
    
    comments = cfm.get_inline_comments(page_id)
    if not comments:
        logger.info("No open comments found.")
        return state
        
    doc = state.get("hld_document")
    if not doc:
        return state
        
    doc_text = ""
    for sec in doc.sections:
        doc_text += f"## {sec.title}\n"
        for b in sec.blocks:
            doc_text += f"[BLOCK_ID: {b.block_id}]\n{b.text_payload or b.mermaid_code or b.intent}\n"
            
    invalidated = state.get("invalidated_blocks", [])
    
    for c in comments:
        comment_id = c["id"]
        # v2 API inline comment structure has body.plain.value for comment text
        comment_text = c.get("body", {}).get("plain", {}).get("value", "Unknown comment")
        
        prompt = f"""
        You are the Reviewer Agent. Analyze this user comment on the document:
        "{comment_text}"
        
        Here is the current document state with block IDs:
        {doc_text}
        
        If the comment is ambiguous, set is_ambiguous=True and write a clarification_question.
        If the comment is understood, set intended_action_plan and determine the scope (LOCAL or GLOBAL) and list the affected_block_ids that need to be rewritten to accommodate this change.
        """
        
        try:
            analysis = await llm.with_structured_output(ImpactAnalysis).ainvoke(prompt)
            if analysis.is_ambiguous and analysis.clarification_question:
                logger.info(f"Comment {comment_id} ambiguous. Replying...")
                cfm.reply_to_comment(page_id, comment_id, analysis.clarification_question)
            elif not analysis.is_ambiguous:
                logger.info(f"Comment {comment_id} understood. Affected blocks: {analysis.affected_block_ids}")
                cfm.reply_to_comment(page_id, comment_id, f"Plan accepted: {analysis.intended_action_plan}. Updating document...")
                for bid in analysis.affected_block_ids:
                    if bid not in invalidated:
                        invalidated.append(bid)
                cfm.resolve_comment(comment_id)
        except Exception as e:
            logger.error(f"Error during impact analysis: {e}")
            
    # Mark blocks as pending
    for sec in doc.sections:
        for b in sec.blocks:
            if b.block_id in invalidated:
                b.validation_status = DiagramValidationStatus.PENDING
                
    state["invalidated_blocks"] = invalidated
    return state

def compiler_node(state: PRDGeneratorState):
    """Compiles the final markdown document and updates Confluence with attached images."""
    import markdown
    import uuid
    doc = state["hld_document"]
    
    final_md = f"# {doc.title}\n\n"
    
    # Hybrid UI: Status Macro + Webhook Button
    api_base = "http://localhost:8000" # We will trigger this locally or via ngrok in prod
    page_id = state.get("confluence_page_id", "123")
    thread_id = state.get("thread_id", "default_thread")
    status_color = "Green"
    status_text = "FINALIZED - WAITING FOR REVIEW"
    
    ui_html = f"""
    <ac:structured-macro ac:name="status">
        <ac:parameter ac:name="colour">{status_color}</ac:parameter>
        <ac:parameter ac:name="title">{status_text}</ac:parameter>
    </ac:structured-macro>
    <a href="{api_base}/api/review-page?page_id={page_id}&amp;thread_id={thread_id}">🚀 Trigger Agent Review</a>
    <hr/>
    """
    
    final_html = ui_html + f"<h1>{doc.title}</h1>\n"
    
    cfm = get_confluence(state)
    
    for section in doc.sections:
        final_md += f"## {section.title}\n\n"
        final_html += f"<h2>{section.title}</h2>\n"
        for block in section.blocks:
            if block.block_type == "diagram":
                final_md += f"```mermaid\n{block.mermaid_code}\n```\n\n"
                # Add Mermaid code block to HTML
                code_html = block.mermaid_code.replace('<', '&lt;').replace('>', '&gt;')
                final_html += f'<ac:structured-macro ac:name="code"><ac:parameter ac:name="language">mermaid</ac:parameter><ac:plain-text-body><![CDATA[{code_html}]]></ac:plain-text-body></ac:structured-macro>\n'
                
                # Upload attachment and embed image if available
                logger.info(f"Compiler Node: block.image_path for {block.block_id} is {block.image_path}")
                if block.image_path and os.path.exists(block.image_path) and cfm and page_id:
                    filename = f"diagram_{uuid.uuid4().hex[:8]}.svg"
                    try:
                        logger.info(f"Attaching {filename} to Confluence...")
                        cfm.attach_file(page_id, block.image_path, filename, "image/svg+xml")
                        final_html += f'<ac:image><ri:attachment ri:filename="{filename}" /></ac:image>\n'
                        # Clean up the temporary file so it's not saved locally
                        os.remove(block.image_path)
                    except Exception as e:
                        logger.error(f"Failed to attach and embed image {filename}: {e}")
                        final_html += f"<p><em>[Diagram Image Attachment Failed]</em></p>\n"
                else:
                    logger.warning(f"Image path missing or invalid for block {block.block_id}")
                    final_html += f"<p><em>[Diagram Image Pending or Missing]</em></p>\n"
            else:
                final_md += f"{block.text_payload}\n\n"
                final_html += markdown.markdown(block.text_payload) + "\n"
                
    if cfm and page_id:
        state_html = generate_status_table("Compilation", "✅ Pipeline complete. All diagrams attached and markdown compiled.")
        start_marker = '<div id="autoarchitect-state-table">'
        end_marker = '</div><!-- end-state-table -->'
        full_page_html = f'{start_marker}\n{state_html}\n{end_marker}\n<hr/>\n{final_html}'
        
        # Overwrite the page entirely with the perfectly formatted final HTML
        cfm.update_page(page_id, title=None, new_html=full_page_html)
                
    return {"final_markdown": final_md, "invalidated_blocks": []}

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
