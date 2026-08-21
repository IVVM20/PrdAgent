import json
import httpx
import sys

def run_test():
    url = "http://localhost:8001/api/generate-prd"
    payload = {
        "user_input": "A serverless URL shortener on AWS using API Gateway, Lambda, and DynamoDB.",
        "thread_id": "test-run-2"
    }

    try:
        print("Starting architecture design...", file=sys.stderr)
        with httpx.stream("POST", url, json=payload, timeout=None) as response:
            for line in response.iter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    if not data_str.strip():
                        continue
                        
                    data = json.loads(data_str)
                    
                    if data.get("is_complete"):
                        print("\n================ FINAL MARKDOWN ================\n", file=sys.stderr)
                        print(data.get("markdown"))
                        return
                    else:
                        print(f"[{data.get('node')}] {data.get('message')}", file=sys.stderr)
    except Exception as e:
        print(f"Error during request: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    run_test()
