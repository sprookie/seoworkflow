import requests
import json
import os
import base64
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

API_KEY = os.getenv("GOOGLE_API_KEY")
if not API_KEY:
    print("Error: GOOGLE_API_KEY not found in .env")
    exit(1)

# Configuration
MODEL_NAME = "google/gemini-3-pro-image-preview" 
# Note: User mentioned "google/gemini-3-pro-image-preview" previously, 
# but "google/gemini-3-pro-image-preview" is the standard valid ID on OpenRouter for Gemini 3 Pro Image Preview.
# If you specifically need the preview model, change it here.
# MODEL_NAME = "google/gemini-3-pro-image-preview" 

URL = "https://openrouter.ai/api/v1/chat/completions"
HEADERS = {
    "Authorization": f"Bearer {API_KEY}",
    "Content-Type": "application/json",
    "HTTP-Referer": "https://github.com/langchain-ai/langgraph",
    "X-Title": "SeoWorkflowTest"
}

def encode_image(image_path):
    """Encodes a local image file to a base64 string."""
    with open(image_path, "rb") as image_file:
        return base64.b64encode(image_file.read()).decode('utf-8')

def save_base64_image(image_url, filename_base):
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
            print(f"Successfully saved image to {filename}")
            return filename
        except Exception as decode_err:
            print(f"Error decoding/saving image: {decode_err}")
    else:
        print(f"Image URL is not a base64 data URL: {image_url[:50]}...")
    return None

def generate_image(prompt, image_paths=None, output_prefix="gen"):
    """
    Generates an image using the LLM.
    Supports text-to-image and image-to-image (multimodal input).
    """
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
                    print(f"Attached image for input: {img_path}")
                except Exception as e:
                    print(f"Failed to encode image {img_path}: {e}")
            else:
                print(f"Warning: Image path not found: {img_path}")

    messages.append({"role": "user", "content": content})

    payload = {
        "model": MODEL_NAME,
        "messages": messages
    }
    
    print(f"\nSending request to {MODEL_NAME}...")
    print(f"Prompt: {prompt}")
    if image_paths:
        print(f"Input Images: {image_paths}")

    try:
        response = requests.post(
            url=URL,
            headers=HEADERS,
            data=json.dumps(payload)
        )
        
        print(f"Status Code: {response.status_code}")
        
        if response.status_code != 200:
            print(f"Error: {response.text}")
            return []
        
        result = response.json()
        
        # Avoid printing full result if it contains massive base64 strings
        # print("Full Response:", json.dumps(result, indent=2)) 
        
        saved_files = []
        if result.get("choices"):
            message = result["choices"][0]["message"]
            print(f"Response Content: {message.get('content')}")
            
            # Check for images in the special 'images' field (OpenRouter/Provider specific)
            if message.get("images"):
                print(f"Found {len(message['images'])} images in response.")
                for i, image in enumerate(message["images"]):
                    if isinstance(image, dict) and "image_url" in image:
                         image_url = image["image_url"]["url"]
                         saved_file = save_base64_image(image_url, f"{output_prefix}_{i}")
                         if saved_file:
                             saved_files.append(saved_file)
            else:
                print("No 'images' field found in response.")
                
        return saved_files

    except Exception as e:
        print(f"Exception during request: {e}")
        return []

if __name__ == "__main__":
    # 1. Text to Image
    print("--- 1. Testing Text-to-Image ---")
    prompt_text = "Generate a futuristic cyberpunk city skyline at night with neon lights."
    generated_files = generate_image(prompt_text, output_prefix="generated_city")
    
    # 2. Image Modification (if image was generated)
    if generated_files:
        print("\n--- 2. Testing Image Modification (Image + Text) ---")
        input_image = generated_files[0]
        modify_prompt = "Change the color scheme to predominantly red and orange, make it look like a watercolor painting."
        
        # Pass the previously generated image as input
        generate_image(modify_prompt, image_paths=[input_image], output_prefix="modified_city")
        
        # 3. Multi-image combination (Simulated by passing the same image twice or different ones)
        # If we had two images, we would pass list of 2. 
        # Let's try to combine the original and the modified one if both exist.
        # Note: This depends heavily on if the model supports multi-image input effectively.
    else:
        print("\nSkipping modification test because no image was generated in step 1.")
    
    print("--- Test Script Completed ---")
