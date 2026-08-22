import json
import asyncio
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from typing import Optional, List
import os

# Import the LangGraph app
from .graph import app

api = FastAPI()
api.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

class ReviewRequest(BaseModel):
    user_input: Optional[str] = None
    requirements_markdown: Optional[str] = None
    thread_id: str
    reviews: Optional[List[dict]] = None # Maps to UserReview
    is_demo: Optional[bool] = None
    template_id: Optional[str] = None
    
    # Confluence Config
    confluence_space: Optional[str] = None
    confluence_api_token: Optional[str] = None
    confluence_domain: Optional[str] = None
    confluence_email: Optional[str] = None

class ResumeRequest(BaseModel):
    thread_id: str
    confluence_page_id: str
    confluence_api_token: str
    confluence_domain: str
    confluence_email: str

@api.post("/api/generate-prd")
async def generate_prd_endpoint(req: ReviewRequest):
    async def event_generator():
        config = {"configurable": {"thread_id": req.thread_id}}
        
        if req.reviews:
            inputs = {"user_reviews": req.reviews}
            stream = app.astream(inputs, config=config, stream_mode="updates") 
        else:
            template = req.template_id or ("demo" if req.is_demo else "standard")
            corpus = req.requirements_markdown or req.user_input or ""
            
            inputs = {
                "thread_id": req.thread_id,
                "is_review_mode": False,
                "raw_input": corpus,
                "template_id": template,
                "diagram_retries": 0, 
                "invalidated_blocks": [], 
                "confluence_space": req.confluence_space or os.environ.get("CONFLUENCE_SPACE"),
                "confluence_api_token": req.confluence_api_token or os.environ.get("CONFLUENCE_API_TOKEN"),
                "confluence_domain": req.confluence_domain or os.environ.get("CONFLUENCE_DOMAIN"),
                "confluence_email": req.confluence_email or os.environ.get("CONFLUENCE_EMAIL"),
                "confluence_page_id": None,
                "current_block_index": 0
            }
            stream = app.astream(inputs, config=config, stream_mode="updates")
            
        async for output in stream:
            for node_name, state_update in output.items():
                payload = {
                    "node": node_name,
                    "message": f"Finished executing: {node_name}",
                    "is_complete": False
                }
                yield f"data: {json.dumps(payload)}\n\n"
                
                if node_name == "compiler" or node_name == "done":
                    final_payload = {
                        "node": "done",
                        "markdown": state_update.get("final_markdown", ""),
                        "is_complete": True
                    }
                    yield f"data: {json.dumps(final_payload)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@api.get("/api/review-page")
async def review_page_endpoint(page_id: str, thread_id: str):
    async def event_generator():
        config = {"configurable": {"thread_id": thread_id}}
        
        # Inject the review mode flag into the state and run
        inputs = {"is_review_mode": True, "confluence_page_id": page_id}
        stream = app.astream(inputs, config=config, stream_mode="updates")
            
        async for output in stream:
            for node_name, state_update in output.items():
                payload = {
                    "node": node_name,
                    "message": f"Finished executing: {node_name}",
                    "is_complete": False
                }
                yield f"data: {json.dumps(payload)}\n\n"
                
                if node_name == "compiler" or node_name == "done":
                    final_payload = {
                        "node": "done",
                        "markdown": "Review generated successfully.",
                        "is_complete": True
                    }
                    yield f"data: {json.dumps(final_payload)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

@api.post("/api/resume-prd")
async def resume_prd_endpoint(req: ResumeRequest):
    async def event_generator():
        config = {"configurable": {"thread_id": req.thread_id}}
        
        # When resuming, LangGraph uses the checkpoint saved in SQLite via checkpointer.
        # We simply call app.astream(None, config) to resume from the last saved state!
        stream = app.astream(None, config=config, stream_mode="updates")
            
        async for output in stream:
            for node_name, state_update in output.items():
                payload = {
                    "node": node_name,
                    "message": f"Finished executing: {node_name}",
                    "is_complete": False
                }
                yield f"data: {json.dumps(payload)}\n\n"
                
                if node_name == "compiler" or node_name == "done":
                    final_payload = {
                        "node": "done",
                        "markdown": state_update.get("final_markdown", ""),
                        "is_complete": True
                    }
                    yield f"data: {json.dumps(final_payload)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")

# Mount the static React build so it is served by FastAPI
# Serve it at the root route
if os.path.exists("frontend/dist"):
    api.mount("/", StaticFiles(directory="frontend/dist", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(api, host="0.0.0.0", port=8000)
