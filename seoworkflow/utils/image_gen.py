import os
import json
import base64
import asyncio
import uuid
import tempfile
import requests
from typing import List, Optional, Dict, Any

# Default configuration
DEFAULT_MODEL_NAME = "google/gemini-3.1-flash-image-preview"
API_URL = "https://openrouter.ai/api/v1/chat/completions"

def encode_image(image_path: str) -> str:
    """Encodes a local image file to a base64 string."""
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

def save_base64_image(image_url: str, filename_base: str) -> Optional[str]:
    """Decodes a base64 data URL and saves it to a file."""
    if image_url.startswith("data:image"):
        try:
            header, encoded = image_url.split(",", 1)
            ext = "png"
            if "image/jpeg" in header:
                ext = "jpg"
            elif "image/webp" in header:
                ext = "webp"
            
            img_data = base64.b64decode(encoded)
            filename = f"{filename_base}.{ext}"
            with open(filename, "wb") as f:
                f.write(img_data)
            return filename
        except Exception as decode_err:
            print(f"Error decoding/saving image: {decode_err}")
            return None
    else:
        # Handle regular URLs if necessary, though Gemini usually returns base64
        print(f"Image URL is not a base64 data URL: {image_url[:50]}...")
        return None

def generate_image(
    prompt: str, 
    api_key: str,
    image_paths: Optional[List[str]] = None, 
    model_name: str = DEFAULT_MODEL_NAME,
    aspect_ratio: Optional[str] = None,
    output_prefix: str = "gen"
) -> List[str]:
    """
    Generates an image using the LLM via OpenRouter.
    Supports text-to-image and image-to-image (multimodal input).
    
    Args:
        prompt: The text prompt for image generation.
        api_key: The OpenRouter API key.
        image_paths: List of paths to local images to include as input.
        model_name: The model to use.
        output_prefix: Prefix for saved image files.
        
    Returns:
        List of paths to saved images.
    """
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "HTTP-Referer": "https://github.com/langchain-ai/langgraph", # Update if needed
        "X-Title": "SeoWorkflow"
    }

    messages = []
    
    # Construct content
    content = [{"type": "text", "text": prompt}]
    
    # Add images if provided
    if image_paths:
        for img_path in image_paths:
            if os.path.exists(img_path):
                try:
                    base64_image = encode_image(img_path)
                    # Determine mime type (simple check)
                    ext = img_path.split('.')[-1].lower()
                    mime_type = f"image/{ext}"
                    if ext == 'jpg': mime_type = "image/jpeg"
                    elif ext == 'svg': mime_type = "image/svg+xml"
                    
                    content.append({
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:{mime_type};base64,{base64_image}"
                        }
                    })
                except Exception as e:
                    print(f"Failed to encode image {img_path}: {e}")
            else:
                print(f"Warning: Image path not found: {img_path}")

    messages.append({"role": "user", "content": content})

    payload = {
        "model": model_name,
        "messages": messages,
        "modalities": ["image", "text"]
    }
    if aspect_ratio:
        payload["image_config"] = {"aspect_ratio": aspect_ratio}
    
    try:
        response = requests.post(
            url=API_URL,
            headers=headers,
            data=json.dumps(payload)
        )
        
        if response.status_code != 200:
            try:
                err_json = response.json()
                err_msg = err_json.get("error", {}).get("message") or err_json.get("message") or response.text
            except Exception:
                err_msg = response.text
            raise RuntimeError(f"OpenRouter request failed ({response.status_code}): {err_msg}")
        
        result = response.json()
        saved_files = []
        
        if result.get("choices"):
            message = result["choices"][0]["message"]
            
            # Check for images in the special 'images' field (OpenRouter/Provider specific)
            if message.get("images"):
                for i, image in enumerate(message["images"]):
                    if isinstance(image, dict) and "image_url" in image:
                        image_url = image["image_url"].get("url") if isinstance(image["image_url"], dict) else image["image_url"]
                        if isinstance(image_url, str):
                            saved_file = save_base64_image(image_url, f"{output_prefix}_{i}")
                            if saved_file:
                                saved_files.append(saved_file)
                    elif isinstance(image, str):
                        saved_file = save_base64_image(image, f"{output_prefix}_{i}")
                        if saved_file:
                            saved_files.append(saved_file)
            else:
                content_val = message.get("content")
                if isinstance(content_val, list):
                    for i, part in enumerate(content_val):
                        if not isinstance(part, dict):
                            continue
                        image_url_obj = part.get("image_url")
                        if isinstance(image_url_obj, dict):
                            url = image_url_obj.get("url")
                            if isinstance(url, str):
                                saved_file = save_base64_image(url, f"{output_prefix}_{i}")
                                if saved_file:
                                    saved_files.append(saved_file)
                        elif isinstance(image_url_obj, str):
                            saved_file = save_base64_image(image_url_obj, f"{output_prefix}_{i}")
                            if saved_file:
                                saved_files.append(saved_file)
                
        return saved_files

    except Exception as e:
        raise RuntimeError(str(e))
