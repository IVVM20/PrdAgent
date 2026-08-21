import os
import re
import sys

def patch_file(filepath):
    if not os.path.exists(filepath):
        print(f"File not found: {filepath}")
        sys.exit(1)

    with open(filepath, 'r') as f:
        content = f.read()

    # Pattern for line 363:
    # context = await asyncio.gather(
    #     *[
    #         self._process_sub_query(sub_query, scraped_data, query_domains)
    #         for sub_query in sub_queries
    #     ]
    # )
    
    pattern1 = r"context = await asyncio\.gather\(\s*\*\[\s*self\._process_sub_query\(sub_query, scraped_data, query_domains\)\s*for sub_query in sub_queries\s*\]\s*\)"
    replacement1 = """context = []
            for sub_query in sub_queries:
                import asyncio
                res = await self._process_sub_query(sub_query, scraped_data, query_domains)
                context.append(res)
                await asyncio.sleep(1.2)"""

    # Pattern for line 272:
    # context = await asyncio.gather(
    #     *[
    #         self._process_sub_query_with_vectorstore(sub_query, filter)
    #         for sub_query in sub_queries
    #     ]
    # )
    
    pattern2 = r"context = await asyncio\.gather\(\s*\*\[\s*self\._process_sub_query_with_vectorstore\(sub_query, filter\)\s*for sub_query in sub_queries\s*\]\s*\)"
    replacement2 = """context = []
        for sub_query in sub_queries:
            import asyncio
            res = await self._process_sub_query_with_vectorstore(sub_query, filter)
            context.append(res)
            await asyncio.sleep(1.2)"""

    new_content = re.sub(pattern1, replacement1, content, flags=re.MULTILINE)
    new_content = re.sub(pattern2, replacement2, new_content, flags=re.MULTILINE)

    if content == new_content:
        print("Warning: No changes made. Pattern might not match.")
    else:
        with open(filepath, 'w') as f:
            f.write(new_content)
        print("Successfully patched gpt_researcher!")

if __name__ == "__main__":
    if len(sys.argv) > 1:
        patch_file(sys.argv[1])
    else:
        patch_file("/usr/local/lib/python3.11/site-packages/gpt_researcher/skills/researcher.py")
