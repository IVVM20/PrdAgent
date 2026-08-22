import requests
import json
import logging
from typing import Optional

logger = logging.getLogger(__name__)

class ConfluenceManager:
    def __init__(self, domain: str, email: str, api_token: str):
        if domain.startswith("http"):
            self.base_url = domain
        else:
            self.base_url = f"https://{domain}"
            
        self.auth = (email, api_token)
        self.headers = {
            "Accept": "application/json",
            "Content-Type": "application/json"
        }

    def _get_space_id(self, space_key: str) -> Optional[str]:
        # Using v2 api to get space id
        url = f"{self.base_url}/wiki/api/v2/spaces"
        params = {"keys": space_key}
        res = requests.get(url, headers=self.headers, auth=self.auth, params=params)
        res.raise_for_status()
        results = res.json().get("results", [])
        if results:
            return results[0]["id"]
        return None

    def create_page(self, space: str, title: str, initial_html: str) -> str:
        space_id = self._get_space_id(space)
        if not space_id:
            raise ValueError(f"Could not find space ID for space key: {space}")
            
        url = f"{self.base_url}/wiki/api/v2/pages"
        payload = {
            "spaceId": space_id,
            "status": "current",
            "title": title,
            "body": {
                "representation": "storage",
                "value": initial_html
            }
        }
        res = requests.post(url, headers=self.headers, auth=self.auth, json=payload)
        if not res.ok:
            logger.error(f"Error creating page: {res.text}")
        res.raise_for_status()
        return res.json()["id"]

    def get_page_content(self, page_id: str) -> str:
        url = f"{self.base_url}/wiki/api/v2/pages/{page_id}?body-format=storage"
        res = requests.get(url, headers=self.headers, auth=self.auth)
        res.raise_for_status()
        return res.json()["body"]["storage"]["value"]

    def update_page(self, page_id: str, title: Optional[str], new_html: str):
        # We need the current version number to update
        url_get = f"{self.base_url}/wiki/api/v2/pages/{page_id}"
        res_get = requests.get(url_get, headers=self.headers, auth=self.auth)
        res_get.raise_for_status()
        current_version = res_get.json()["version"]["number"]
        current_title = res_get.json()["title"]
        
        url = f"{self.base_url}/wiki/api/v2/pages/{page_id}"
        payload = {
            "id": page_id,
            "status": "current",
            "title": title or current_title,
            "body": {
                "representation": "storage",
                "value": new_html
            },
            "version": {
                "number": current_version + 1,
                "message": "AutoArchitect incremental update"
            }
        }
        res = requests.put(url, headers=self.headers, auth=self.auth, json=payload)
        if not res.ok:
            logger.error(f"Error updating page: {res.text}")
        res.raise_for_status()

    def append_to_page(self, page_id: str, title: Optional[str], append_html: str):
        current_html = self.get_page_content(page_id)
        new_html = current_html + "\n" + append_html
        self.update_page(page_id, title, new_html)

    def update_state_table(self, page_id: str, title: Optional[str], state_html: str):
        current_html = self.get_page_content(page_id)
        
        start_marker = '<div id="autoarchitect-state-table">'
        end_marker = '</div><!-- end-state-table -->'
        
        new_table_html = f'{start_marker}\n{state_html}\n{end_marker}'
        
        if start_marker in current_html and end_marker in current_html:
            before = current_html.split(start_marker)[0]
            after = current_html.split(end_marker)[1]
            new_html = before + new_table_html + after
        else:
            new_html = new_table_html + "\n<hr/>\n" + current_html
            
        self.update_page(page_id, title, new_html)

    def get_inline_comments(self, page_id: str) -> list:
        url = f"{self.base_url}/wiki/api/v2/pages/{page_id}/inline-comments?body-format=plain"
        res = requests.get(url, headers=self.headers, auth=self.auth)
        if res.ok:
            return [c for c in res.json().get("results", []) if c.get("status") != "resolved"]
        return []

    def reply_to_comment(self, page_id: str, parent_comment_id: str, reply_text: str):
        # In Confluence v1, a reply is just a comment whose container is the page, but parent is the comment?
        # Actually, in v1, to reply to a comment, the container is the page and we pass 'parent' with the comment id.
        # Wait, easiest is container={"id": page_id, "type": "page"}, ancestors=[{"id": parent_comment_id}]
        # Let's try v1 for creating comments.
        url = f"{self.base_url}/wiki/rest/api/content"
        payload = {
            "type": "comment",
            "container": {"id": page_id, "type": "page"},
            "ancestors": [{"id": parent_comment_id}],
            "body": {"storage": {"value": f"<p>{reply_text}</p>", "representation": "storage"}}
        }
        res = requests.post(url, headers=self.headers, auth=self.auth, json=payload)
        if not res.ok:
            logger.error(f"Error replying to comment: {res.text}")

    def resolve_comment(self, comment_id: str):
        url = f"{self.base_url}/wiki/api/v2/inline-comments/{comment_id}"
        payload = {"status": "resolved"}
        res = requests.put(url, headers=self.headers, auth=self.auth, json=payload)
        if not res.ok:
            logger.error(f"Error resolving comment: {res.text}")

    def attach_file(self, page_id: str, file_path: str, filename: str, content_type: str = "image/png") -> None:
        url = f"{self.base_url}/wiki/rest/api/content/{page_id}/child/attachment"
        headers = {
            "Accept": "application/json",
            "X-Atlassian-Token": "nocheck"
        }
        with open(file_path, "rb") as f:
            files = {
                "file": (filename, f, content_type)
            }
            res = requests.post(url, headers=headers, auth=self.auth, files=files)
            # 400 Bad Request if file with same name exists, we could handle it by updating it,
            # but for now we just log it. Or we can just ignore 400s if it's the exact same name.
            if not res.ok and "Cannot add a new attachment with same file name" not in res.text:
                logger.error(f"Error attaching file: {res.text}")
                res.raise_for_status()
