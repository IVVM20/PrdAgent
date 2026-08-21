# AutoArchitect (PRD Agent)

AutoArchitect is a multi-agent LangGraph pipeline designed to autonomously research, design, and draft massive, highly detailed technical architecture documents from a simple one-sentence prompt.

It leverages a "Just-In-Time" (JIT) research approach via `gpt-researcher`, utilizing a localized `open-tavily` search engine to crawl the web for up-to-date technical documentation. It also features a self-healing diagram compilation loop that uses a headless browser to mathematically validate Mermaid diagram syntax before returning the final document.

---

## 🏗️ System Architecture

AutoArchitect runs as a unified Docker Compose stack, bringing together the FastAPI backend, the LangGraph agent state machine, and the local open-source search engine.

```mermaid
flowchart TB
    subgraph Docker_Compose["Docker Compose Stack"]
        API["FastAPI App (Port 8001)"]
        
        subgraph Agents["LangGraph State Machine"]
            LG["Nodes (Inception, Blueprint, Drafting, Diagrammer)"]
        end
        
        subgraph Tools["Agent Tools"]
            GPTR["GPT-Researcher (Local Source)"]
            MMDC["Mermaid-CLI (Headless Chromium)"]
        end
        
        subgraph Search_Engine["Open-Tavily API"]
            Tavily["Tavily-Open Server (Port 3000)"]
            Redis[(Redis Cache)]
            SearxNG["SearxNG (Scraper)"]
            Browserless["Browserless (Headless Crawling)"]
        end
        
        API --> Agents
        Agents --> GPTR
        Agents --> MMDC
        GPTR -->|Queries| Tavily
        Tavily --> Redis
        Tavily --> SearxNG
        Tavily --> Browserless
    end
```

---

## 🤖 Agent Sequence & Feedback Loop

The generation process is divided into distinct phases. The most powerful feature is the **Linter Feedback Loop**: if the `diagrammer` agent writes invalid Mermaid syntax, the `linter` runs it through a real compiler, captures the crash logs, and feeds them back to the `diagrammer` to fix itself.

```mermaid
sequenceDiagram
    participant User
    participant API as FastAPI
    participant LG as LangGraph State
    participant GPTR as GPT-Researcher
    participant MMDC as Mermaid Compiler

    User->>API: POST /api/generate-prd
    API->>LG: Initialize State (Prompt)
    
    rect rgb(30, 30, 30)
        Note right of LG: 1. Inception Phase
        LG->>LG: Normalize project name
    end
    
    rect rgb(30, 30, 30)
        Note right of LG: 2. Blueprint Phase
        LG->>LG: Design document chapters & blocks
    end
    
    rect rgb(30, 30, 30)
        Note right of LG: 3. Drafting Phase
        loop For each text block
            LG->>GPTR: Trigger JIT Research
            GPTR-->>LG: Return technical context
            LG->>LG: Draft Markdown content
        end
    end
    
    rect rgb(30, 45, 30)
        Note right of LG: 4. Diagram & Linter Loop
        loop Until Valid (Max 3 retries)
            LG->>LG: Generate Mermaid Syntax
            LG->>MMDC: Compile diagram to SVG
            alt Syntax Error
                MMDC--xLG: Return terminal traceback
                LG->>LG: Self-correct syntax
            else Success
                MMDC-->>LG: Return code 0
            end
        end
    end
    
    LG-->>API: Return massive Markdown HLD
    API-->>User: JSON Response
```

---

## 🚀 Quickstart

1. **Configure Environment**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and add your `OPENROUTER_API_KEY`. 
   *(Optional: Bumping `OPENROUTER_MODEL` to a smarter model like `anthropic/claude-3.5-sonnet` will yield significantly better architecture diagrams).*

2. **Start the Stack**
   ```bash
   docker compose up -d --build
   ```

---

## 💻 API Usage Examples

The API is exposed on `http://localhost:8001`.

### 1. Fast Demo Mode
Demo mode skips the web research phase and hardcodes the blueprint to exactly 1 chapter and 1 diagram. It is designed to run in under 30 seconds to quickly verify that the LLM connection and the Mermaid-CLI feedback loop are functioning correctly.

```bash
curl -X POST "http://localhost:8001/api/generate-prd" \
     -H "Content-Type: application/json" \
     -d '{
           "prompt": "A serverless URL shortener on AWS",
           "is_demo": true
         }'
```

### 2. Full Architecture Generation
The standard mode will design a massive, multi-chapter document, execute dozens of concurrent web searches to research technical context, draft the markdown, and compile all diagrams. *(Note: This can take 2-5 minutes depending on the LLM's speed).*

```bash
curl -X POST "http://localhost:8001/api/generate-prd" \
     -H "Content-Type: application/json" \
     -d '{
           "prompt": "A microservices e-commerce platform using Kubernetes and Kafka",
           "is_demo": false
         }'
```
