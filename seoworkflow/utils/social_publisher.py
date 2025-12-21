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
