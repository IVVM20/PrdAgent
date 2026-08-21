import asyncio
import os
from gpt_researcher import GPTResearcher

async def test_tavily():
    print("Initializing GPT-Researcher with Open-Tavily...")
    query = "What is the capital of France?"
    
    # Initialize the researcher
    researcher = GPTResearcher(query=query, report_type="research_report")
    
    print(f"Conducting research for: '{query}'")
    await researcher.conduct_research()
    
    print("Writing report...")
    report = await researcher.write_report()
    
    print("\n=== FINAL RESEARCH REPORT ===")
    print(report)

if __name__ == "__main__":
    asyncio.run(test_tavily())
