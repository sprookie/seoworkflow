import os
import httpx
import json
import logging

logger = logging.getLogger(__name__)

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

async def publish_to_notion(access_token: str, parent_id: str, title: str, content: str, image_path: str = None):
    """
    Publish content to a Notion Page or Database.
    If parent_id is a Database, creates a new Page inside it.
    If parent_id is a Page, appends blocks to it.
    """
    timeout = httpx.Timeout(30.0, connect=10.0) # Increase timeout
    async with httpx.AsyncClient(timeout=timeout) as client:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Notion-Version": "2022-06-28",
            "Content-Type": "application/json"
        }

        # 1. Determine if parent is Database or Page
        # We assume Database for creating new blog entries usually, but handle both.
        try:
            obj_resp = await client.get(f"https://api.notion.com/v1/databases/{parent_id}", headers=headers)
            is_database = obj_resp.status_code == 200
        except httpx.ConnectTimeout:
            logger.error("Notion API Connection Timeout (Check Parent ID)")
            return False

        # Prepare blocks
        # Split content by paragraphs roughly
        paragraphs = [p for p in content.split('\n') if p.strip()]
        
        # Notion Block Limit per request is 100. We should batch if content is long.
        # But for creation, we can only pass children once.
        # Strategy: Create page with first batch (Header + Image + First few paras), then append children.
        
        all_blocks = []
        
        # Add Image Block first if exists
        if image_path and image_path.startswith("http"):
             all_blocks.append({
                "object": "block",
                "type": "image",
                "image": {
                    "type": "external",
                    "external": {"url": image_path}
                }
            })

        for p in paragraphs:
            # Chunk long paragraphs to 2000 chars limit
            if len(p) > 2000:
                chunks = [p[i:i+2000] for i in range(0, len(p), 2000)]
                for c in chunks:
                    all_blocks.append({
                        "object": "block",
                        "type": "paragraph",
                        "paragraph": {
                            "rich_text": [{"type": "text", "text": {"content": c}}]
                        }
                    })
            else:
                all_blocks.append({
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {
                        "rich_text": [{"type": "text", "text": {"content": p}}]
                    }
                })

        # Batch 1: Initial Creation (Max 100 blocks, safely take 50)
        initial_blocks = all_blocks[:50]
        remaining_blocks = all_blocks[50:]

        page_id = None
        
        try:
            if is_database:
                # Create Page in Database
                body = {
                    "parent": {"database_id": parent_id},
                    "properties": {
                        "Name": { 
                            "title": [{"text": {"content": title}}]
                        }
                    },
                    "children": initial_blocks
                }
                url = "https://api.notion.com/v1/pages"
            else:
                # Create Sub-Page
                body = {
                    "parent": {"page_id": parent_id},
                    "properties": {
                        "title": [{"text": {"content": title}}]
                    },
                    "children": initial_blocks
                }
                url = "https://api.notion.com/v1/pages"

            resp = await client.post(url, json=body, headers=headers)
            
            if resp.status_code != 200:
                logger.error(f"Failed to create Notion page: {resp.text}")
                return False
                
            page_id = resp.json().get("id")
            
            # Batch Append Remaining Blocks
            if remaining_blocks and page_id:
                append_url = f"https://api.notion.com/v1/blocks/{page_id}/children"
                
                # Split remaining into chunks of 100
                batch_size = 100
                for i in range(0, len(remaining_blocks), batch_size):
                    batch = remaining_blocks[i:i+batch_size]
                    await client.patch(append_url, json={"children": batch}, headers=headers)
                    # Small delay to be nice to API
                    await asyncio.sleep(0.5)

            logger.info("Successfully published to Notion (Full Content)")
            return True

        except Exception as e:
            logger.error(f"Notion Publish Error: {str(e)}")
            return False
