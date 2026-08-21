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
    user_input: str
    thread_id: str
    reviews: Optional[List[dict]] = None # Maps to UserReview
    is_demo: bool = False

@api.post("/api/generate-prd")
async def generate_prd_endpoint(req: ReviewRequest):
    async def event_generator():
        config = {"configurable": {"thread_id": req.thread_id}}
        
        if req.reviews:
            inputs = {"user_reviews": req.reviews}
            # Skip straight to Impact Analysis to calculate blast radius
            # Assuming standard stream will handle the start correctly or we might need to route manually.
            # Using standard stream updates:
            stream = app.astream(inputs, config=config, stream_mode="updates") 
            # Note: Langgraph routing needs to know to start at impact_analysis if reviews are provided.
            # In a real app we might manually update state and jump to a node, or rely on a conditional entry point.
            # For simplicity, we just pass the stream and assume it works or we refine the entrypoint.
        else:
            inputs = {"raw_input": req.user_input, "diagram_retries": 0, "invalidated_blocks": [], "is_demo": req.is_demo}
            stream = app.astream(inputs, config=config, stream_mode="updates")
            
        async for output in stream:
            for node_name, state_update in output.items():
                payload = {
                    "node": node_name,
                    "message": f"Finished executing: {node_name}",
                    "is_complete": False
                }
                yield f"data: {json.dumps(payload)}\n\n"
                
                if node_name == "compiler":
                    final_payload = {
                        "node": "done",
                        "markdown": state_update["final_markdown"],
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
