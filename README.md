# AutoArchitect (PRD Agent)

AutoArchitect is a multi-agent LangGraph pipeline designed to autonomously research, design, and draft massive, highly detailed technical architecture documents from markdown requirements.

It leverages a "Just-In-Time" (JIT) research approach via `gpt-researcher`, utilizing a localized `open-tavily` search engine to crawl the web for up-to-date technical documentation. It features a robust Confluence integration that streams the document block-by-block to your workspace, and a self-healing diagram compilation loop that uses a headless browser to mathematically validate and render Mermaid diagrams.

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
            CFM["Confluence Manager"]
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
        Agents --> CFM
        CFM -->|Block-by-Block Sync| Confluence["Atlassian Confluence"]
        GPTR -->|Queries| Tavily
        Tavily --> Redis
        Tavily --> SearxNG
        Tavily --> Browserless
    end
```

---

## 🤖 Agent Sequence & Feedback Loop

The generation process is divided into distinct phases. The most powerful features are the **Incremental Confluence Sync** and the **Linter Feedback Loop**:

1. **Inception & Blueprint**: Ingests massive Markdown payloads (`requirements_markdown`). Generates a document template and automatically pre-injects an "Original Requirements Context" block to preserve your exact raw input.
2. **Drafting Phase**: Iterates through each block, executes targeted web research, drafts the content, and pushes it live to Confluence immediately.
3. **Diagram & Linter Loop**: Generates Mermaid syntax. If the syntax is invalid, it is routed back to the LLM with the compiler crash logs to fix itself.
4. **Ephemeral Image Rendering**: Valid diagrams are rendered to `.png` locally via Puppeteer. The images are securely uploaded as attachments to Confluence, embedded directly into the page beneath the raw Mermaid code block, and the local files are instantly deleted to preserve disk space.

---

## 🚀 Quickstart

1. **Configure Environment**
   ```bash
   cp .env.example .env
   ```
   Open `.env` and add your keys:
   - `OPENROUTER_API_KEY`: Required for the LLM.
   - `CONFLUENCE_DOMAIN`: e.g., `mti-digital-development.atlassian.net`
   - `CONFLUENCE_EMAIL`: Your Atlassian login email.
   - `CONFLUENCE_API_TOKEN`: Your Atlassian API token.

2. **Start the Stack**
   ```bash
   docker compose up -d --build
   ```

---

## 💻 API Usage Examples

The API is exposed on `http://localhost:8001/api/generate-prd`. It expects a JSON payload containing the raw requirements and a `template_id` (either `"demo"` or `"standard"`).

Documents will be generated in your Confluence workspace under the **`PRDAGENT`** space key.

### 1. Fast Demo Template
Demo mode skips the web research phase and hardcodes the blueprint to exactly 1 chapter and 1 diagram. It is designed to quickly verify the Confluence API connection, image attachment rendering, and the Mermaid-CLI feedback loop.

```bash
curl -N -X POST "http://localhost:8001/api/generate-prd" \
     -H "Content-Type: application/json" \
     -d '{
           "requirements_markdown": "# Serverless URL Shortener\n\n## Goal\nBuild a scalable URL shortener using AWS serverless technologies.\n\n## Constraints\n- Use AWS Lambda\n- Use DynamoDB\n- No containers\n- High throughput",
           "template_id": "demo",
           "thread_id": "test-confluence-thread-1"
         }'
```

### 2. Full Architecture Generation
The standard template will call the LLM to dynamically design a massive, multi-chapter document based on your payload. It executes dozens of concurrent web searches, drafts the markdown, validates diagrams, and renders them to Confluence. *(Note: This can take 2-5 minutes depending on the LLM's speed).*

```bash
curl -N -X POST "http://localhost:8001/api/generate-prd" \
     -H "Content-Type: application/json" \
     -d '{
           "requirements_markdown": "# Enterprise E-Commerce Platform\n\nBuild a microservices architecture using Kubernetes and Kafka...",
           "template_id": "standard"
         }'
```
