# Stage 1: Build the React frontend
FROM node:20 AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package*.json ./
RUN npm install
COPY frontend/ ./
RUN npm run build

# Stage 2: Build the Python backend and serve
FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1

# Install system dependencies for mermaid-cli
RUN apt-get update && apt-get install -y nodejs npm chromium && rm -rf /var/lib/apt/lists/*
RUN npm install -g @mermaid-js/mermaid-cli

# Install dependencies
COPY requirements.txt .
COPY gpt-researcher/ ./gpt-researcher/
RUN pip install --no-cache-dir -r requirements.txt

# Copy backend code
COPY backend/ ./backend/

# Patch GPT-Researcher to route Tavily requests to Open-Tavily API
RUN sed -i 's|https://api.tavily.com/search|http://tavily-open:3000/tavily/search|g' /app/gpt-researcher/gpt_researcher/retrievers/tavily/tavily_search.py

# Copy built frontend from Stage 1
COPY --from=frontend-builder /app/frontend/dist /app/frontend/dist

# Expose the port
EXPOSE 8000

# Run FastAPI via Uvicorn
CMD ["uvicorn", "backend.main:api", "--host", "0.0.0.0", "--port", "8000"]
