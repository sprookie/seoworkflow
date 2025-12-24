import os
import httpx
import logging
import re
import asyncio
from typing import List, Dict, Any
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = logging.getLogger(__name__)

# --- Markdown Parsing Helpers ---

def parse_inline_styles(text: str) -> List[Dict[str, Any]]:
    """
    Parses inline markdown: **bold**, [link](url), `code`.
    Returns Notion Rich Text objects.
    """
    parts = []
    # Regex for tokens: 
    # 1. Bold: \*\*(.*?)\*\*
    # 2. Link: \[(.*?)\]\((.*?)\)
    # 3. Code: `(.*?)`
    pattern = r'(\*\*.*?\*\*|\[.*?\]\(.*?\)|`.*?`)'
    
    tokens = re.split(pattern, text)
    
    for token in tokens:
        if not token:
            continue
            
        if token.startswith('**') and token.endswith('**'):
            content = token[2:-2]
            parts.append({
                "type": "text",
                "text": {"content": content},
                "annotations": {"bold": True}
            })
        elif token.startswith('`') and token.endswith('`'):
            content = token[1:-1]
            parts.append({
                "type": "text",
                "text": {"content": content},
                "annotations": {"code": True}
            })
        elif token.startswith('[') and token.endswith(')'):
            # Parse link: [text](url)
            m = re.match(r'\[(.*?)\]\((.*?)\)', token)
            if m:
                link_text, link_url = m.groups()
                parts.append({
                    "type": "text",
                    "text": {
                        "content": link_text,
                        "link": {"url": link_url}
                    }
                })
            else:
                parts.append({"type": "text", "text": {"content": token}})
        else:
            parts.append({"type": "text", "text": {"content": token}})
            
    return parts if parts else [{"type": "text", "text": {"content": ""}}]

def markdown_to_notion_blocks(markdown_text: str) -> List[Dict[str, Any]]:
    blocks = []
    lines = markdown_text.split('\n')
    
    in_table = False
    table_rows = []
    
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()
        
        # --- Table Handling ---
        if line.strip().startswith('|'):
            if not in_table:
                in_table = True
                table_rows = []
            
            # Check if separator line |---|
            if re.match(r'^\s*\|[\s-]+\|\s*', line) or set(line.strip()) <= {'|', '-', ' ', ':'}:
                i += 1
                continue
                
            # Parse row
            cells = [c.strip() for c in line.strip().strip('|').split('|')]
            row_cells = []
            for cell in cells:
                row_cells.append(parse_inline_styles(cell))
            table_rows.append(row_cells)
            
            i += 1
            continue
        else:
            if in_table:
                # Flush table
                if table_rows:
                    table_block = {
                        "object": "block",
                        "type": "table",
                        "table": {
                            "table_width": len(table_rows[0]) if table_rows else 0,
                            "has_column_header": True, 
                            "children": []
                        }
                    }
                    for row in table_rows:
                        table_block["table"]["children"].append({
                            "type": "table_row",
                            "table_row": {
                                "cells": row
                            }
                        })
                    blocks.append(table_block)
                in_table = False
                table_rows = []
        
        if not line.strip():
            i += 1
            continue

        # --- Headers ---
        if line.startswith('# '):
            blocks.append({
                "object": "block",
                "type": "heading_1",
                "heading_1": {"rich_text": parse_inline_styles(line[2:].strip())}
            })
        elif line.startswith('## '):
            blocks.append({
                "object": "block",
                "type": "heading_2",
                "heading_2": {"rich_text": parse_inline_styles(line[3:].strip())}
            })
        elif line.startswith('### '):
            blocks.append({
                "object": "block",
                "type": "heading_3",
                "heading_3": {"rich_text": parse_inline_styles(line[4:].strip())}
            })
        
        # --- Lists ---
        elif line.lstrip().startswith('- ') or line.lstrip().startswith('* '):
            content = line.lstrip()[2:].strip()
            blocks.append({
                "object": "block",
                "type": "bulleted_list_item",
                "bulleted_list_item": {"rich_text": parse_inline_styles(content)}
            })
        elif re.match(r'^\s*\d+\.\s', line):
            # Numbered list
            content = re.sub(r'^\s*\d+\.\s', '', line).strip()
            blocks.append({
                "object": "block",
                "type": "numbered_list_item",
                "numbered_list_item": {"rich_text": parse_inline_styles(content)}
            })
            
        # --- Quotes ---
        elif line.startswith('> '):
            blocks.append({
                "object": "block",
                "type": "quote",
                "quote": {"rich_text": parse_inline_styles(line[2:].strip())}
            })
            
        # --- Paragraph (Default) ---
        else:
            # Handle long paragraphs
            text = line.strip()
            if len(text) > 2000:
                chunks = [text[j:j+2000] for j in range(0, len(text), 2000)]
                for chunk in chunks:
                    blocks.append({
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {"rich_text": parse_inline_styles(chunk)}
                    })
            else:
                blocks.append({
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": parse_inline_styles(text)}
                })
        
        i += 1
        
    # Flush table if end of file
    if in_table and table_rows:
        table_block = {
            "object": "block",
            "type": "table",
            "table": {
                "table_width": len(table_rows[0]) if table_rows else 0,
                "has_column_header": True,
                "children": []
            }
        }
        for row in table_rows:
            table_block["table"]["children"].append({
                "type": "table_row",
                "table_row": {
                    "cells": row
                }
            })
        blocks.append(table_block)

    return blocks

# --- Retry Logic ---
@retry(
    stop=stop_after_attempt(3), 
    wait=wait_exponential(multiplier=1, min=2, max=10),
    retry=retry_if_exception_type((httpx.ConnectTimeout, httpx.ReadTimeout, httpx.ConnectError))
)
async def _send_notion_request(client, method, url, **kwargs):
    resp = await client.request(method, url, **kwargs)
    if resp.status_code == 429: # Rate limit
        raise httpx.ConnectTimeout("Rate Limited") # Trigger retry
    return resp


async def publish_to_notion(access_token: str, parent_id: str, title: str, content: str, image_path: str = None):
    """
    Publish content to a Notion Page or Database with enhanced stability and Markdown support.
    """
    timeout = httpx.Timeout(60.0, connect=20.0) 
    async with httpx.AsyncClient(timeout=timeout) as client:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json"
        }

        # 1. Determine Parent Type
        try:
            # Try Database first
            obj_resp = await _send_notion_request(client, "GET", f"https://api.notion.com/v1/databases/{parent_id}", headers=headers)
            is_database = obj_resp.status_code == 200
        except Exception as e:
            logger.error(f"Failed to check parent type: {e}")
            return False

        # 2. Parse Content to Blocks
        try:
            content_blocks = markdown_to_notion_blocks(content)
        except Exception as e:
            logger.error(f"Markdown parsing failed: {e}")
            content_blocks = [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": [{"type": "text", "text": {"content": content[:2000]}}]}}]

        # 3. Add Image Block (if exists)
        final_blocks = []
        if image_path and image_path.startswith("http"):
            final_blocks.append({
                "object": "block",
                "type": "image",
                "image": {
                    "type": "external",
                    "external": {"url": image_path}
                }
            })
        
        final_blocks.extend(content_blocks)
        
        # 4. Create Page (Initial Batch)
        initial_batch = final_blocks[:20] 
        remaining_blocks = final_blocks[20:]
        
        try:
            if is_database:
                body = {
                    "parent": {"database_id": parent_id},
                    "properties": {
                        "Name": {"title": [{"text": {"content": title}}]}
                    },
                    "children": initial_batch
                }
            else:
                body = {
                    "parent": {"page_id": parent_id},
                    "properties": {
                        "title": [{"text": {"content": title}}]
                    },
                    "children": initial_batch
                }

            create_resp = await _send_notion_request(client, "POST", "https://api.notion.com/v1/pages", json=body, headers=headers)
            
            if create_resp.status_code != 200:
                logger.error(f"Failed to create Notion page: {create_resp.text}")
                return False
                
            page_id = create_resp.json().get("id")
            logger.info(f"Notion Page Created: {page_id}")
            
            # 5. Append Remaining Blocks (Batching)
            if remaining_blocks:
                append_url = f"https://api.notion.com/v1/blocks/{page_id}/children"
                
                batch_size = 50 
                for i in range(0, len(remaining_blocks), batch_size):
                    batch = remaining_blocks[i:i+batch_size]
                    
                    retry_count = 0
                    success = False
                    while retry_count < 3 and not success:
                        resp = await client.patch(append_url, json={"children": batch}, headers=headers)
                        if resp.status_code == 200:
                            success = True
                        else:
                            logger.warning(f"Append batch {i} failed: {resp.text}. Retrying...")
                            retry_count += 1
                            await asyncio.sleep(2 ** retry_count)
                    
                    if not success:
                        logger.error(f"Failed to append batch {i} after retries. Content incomplete.")
                        return False

            return True

        except Exception as e:
            logger.error(f"Notion Publish Exception: {e}")
            return False

async def publish_to_linkedin(access_token: str, text: str, image_path: str = None):
    """
    Publish content to LinkedIn.
    Requires 'w_member_social' scope.
    """
    async with httpx.AsyncClient() as client:
        # 1. Get User URN (Person ID)
        resp = await client.get(
            "https://api.linkedin.com/v2/userinfo",
            headers={"Authorization": f"Bearer {access_token}"}
        )
        if resp.status_code != 200:
            logger.error(f"Failed to get LinkedIn user info: {resp.text}")
            return False
            
        user_sub = resp.json().get("sub")
        author_urn = f"urn:li:person:{user_sub}"

        # 2. Register Image (if exists)
        image_asset = None
        if image_path and os.path.exists(image_path):
            # Step 2a: Initialize Upload
            register_url = "https://api.linkedin.com/v2/assets?action=registerUpload"
            register_body = {
                "registerUploadRequest": {
                    "recipes": ["urn:li:digitalmediaRecipe:feedshare-image"],
                    "owner": author_urn,
                    "serviceRelationships": [{
                        "relationshipType": "OWNER",
                        "identifier": "urn:li:userGeneratedContent"
                    }]
                }
            }
            reg_resp = await client.post(register_url, json=register_body, headers={"Authorization": f"Bearer {access_token}"})
            if reg_resp.status_code == 200:
                upload_data = reg_resp.json()
                upload_url = upload_data['value']['uploadMechanism']['com.linkedin.digitalmedia.uploading.MediaUploadHttpRequest']['uploadUrl']
                image_asset = upload_data['value']['asset']
                
                # Step 2b: Upload Binary
                with open(image_path, "rb") as f:
                    await client.put(upload_url, content=f.read(), headers={"Authorization": f"Bearer {access_token}"})
            else:
                logger.error(f"Failed to register LinkedIn upload: {reg_resp.text}")

        # 3. Create Post (UGC Post)
        post_url = "https://api.linkedin.com/v2/ugcPosts"
        
        share_content = {
            "shareCommentary": {
                "text": text
            },
            "shareMediaCategory": "NONE"
        }

        if image_asset:
            share_content["shareMediaCategory"] = "IMAGE"
            share_content["media"] = [{
                "status": "READY",
                "description": {"text": "Generated Image"},
                "media": image_asset,
                "title": {"text": "Blog Image"}
            }]

        post_body = {
            "author": author_urn,
            "lifecycleState": "PUBLISHED",
            "specificContent": {
                "com.linkedin.ugc.ShareContent": share_content
            },
            "visibility": {
                "com.linkedin.ugc.MemberNetworkVisibility": "PUBLIC"
            }
        }

        post_resp = await client.post(post_url, json=post_body, headers={"Authorization": f"Bearer {access_token}"})
        
        if post_resp.status_code in [200, 201]:
            logger.info("Successfully published to LinkedIn")
            return True
        else:
            logger.error(f"Failed to publish to LinkedIn: {post_resp.text}")
            return False

async def publish_to_instagram(access_token: str, text: str, image_url: str):
    """
    Publish to Instagram Business Account via Graph API.
    Requires: 'instagram_basic', 'instagram_content_publish'
    NOTE: Image URL must be public! Localhost won't work for Instagram API to download.
    For local dev, we might skip actual publishing or need ngrok.
    """
    # 1. Get Page ID -> Instagram Business Account ID
    async with httpx.AsyncClient() as client:
        # Get User's Pages
        pages_resp = await client.get(
            "https://graph.facebook.com/v18.0/me/accounts",
            params={"access_token": access_token}
        )
        if pages_resp.status_code != 200:
            logger.error(f"Failed to get FB Pages: {pages_resp.text}")
            return False
        
        data = pages_resp.json().get("data", [])
        if not data:
            logger.error("No Facebook Pages found")
            return False
            
        # Find first page with connected IG account
        ig_user_id = None
        for page in data:
            # We need to get the IG Business ID for this page
            page_id = page['id']
            page_token = page['access_token'] # Page Access Token
            
            ig_req = await client.get(
                f"https://graph.facebook.com/v18.0/{page_id}",
                params={"fields": "instagram_business_account", "access_token": page_token}
            )
            if ig_req.status_code == 200:
                ig_data = ig_req.json().get("instagram_business_account")
                if ig_data:
                    ig_user_id = ig_data.get("id")
                    break
        
        if not ig_user_id:
            logger.error("No Instagram Business Account connected to User's Pages")
            return False

        # 2. Create Media Container
        # Image URL MUST be public
        container_url = f"https://graph.facebook.com/v18.0/{ig_user_id}/media"
        container_params = {
            "image_url": image_url,
            "caption": text,
            "access_token": access_token 
        }
        
        cont_resp = await client.post(container_url, params=container_params)
        if cont_resp.status_code != 200:
            logger.error(f"Failed to create IG Media Container: {cont_resp.text}")
            return False
            
        creation_id = cont_resp.json().get("id")

        # 3. Publish Media
        publish_url = f"https://graph.facebook.com/v18.0/{ig_user_id}/media_publish"
        pub_params = {
            "creation_id": creation_id,
            "access_token": access_token
        }
        
        final_resp = await client.post(publish_url, params=pub_params)
        if final_resp.status_code == 200:
            logger.info("Successfully published to Instagram")
            return True
        else:
            logger.error(f"Failed to publish to Instagram: {final_resp.text}")
            return False
