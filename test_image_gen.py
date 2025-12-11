import os
from dotenv import load_dotenv
from seoworkflow.utils.image_gen import generate_image

# Load environment variables
load_dotenv()

API_KEY = os.getenv("GOOGLE_API_KEY") # Or OPENROUTER_API_KEY if you prefer, but using what was there
if not API_KEY:
    print("Error: GOOGLE_API_KEY not found in .env")
    exit(1)

if __name__ == "__main__":
    print("--- Testing Image Generation Utility ---")

    # 1. Text to Image
    print("\n--- 1. Testing Text-to-Image ---")
    prompt_text = "Generate a futuristic cyberpunk city skyline at night with neon lights."
    generated_files = generate_image(prompt_text, API_KEY, output_prefix="test_gen_city")
    
    if generated_files:
        print(f"Generated images: {generated_files}")

        # 2. Image Modification (Image + Text)
        print("\n--- 2. Testing Image Modification (Image + Text) ---")
        input_image = generated_files[0]
        modify_prompt = "Change the color scheme to predominantly red and orange, make it look like a watercolor painting."
        
        modified_files = generate_image(
            modify_prompt, 
            API_KEY, 
            image_paths=[input_image], 
            output_prefix="test_mod_city"
        )
        print(f"Modified images: {modified_files}")
        
    else:
        print("Failed to generate initial image, skipping modification test.")
    
    print("\n--- Test Script Completed ---")
