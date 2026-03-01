import streamlit as st
import os
import json
from dotenv import load_dotenv
from seoworkflow.utils.image_gen import generate_image

# Load environment variables
load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")

st.set_page_config(page_title="Image Studio", layout="wide")

st.title("🎨 Image Studio")
st.markdown("Independent tool for Image Generation, Editing & Composition")

if not API_KEY:
    st.error("GOOGLE_API_KEY not found in .env. Please set it to continue.")
    st.stop()

# Initialize Session State
if "selected_image_for_edit" not in st.session_state:
    st.session_state.selected_image_for_edit = None
if "generated_history" not in st.session_state:
    st.session_state.generated_history = []

# Sidebar controls
st.sidebar.header("Configuration")
model_name = st.sidebar.text_input("Model Name", value="google/gemini-3.1-flash-image-preview")

# Tabs for different modes
tab1, tab2 = st.tabs(["Generate / Edit", "Gallery"])

with tab1:
    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("Input")
        
        # Display selected image for editing
        if st.session_state.selected_image_for_edit:
            st.info("Currently editing selected image:")
            st.image(st.session_state.selected_image_for_edit, caption="Selected Base Image", width=300)
            if st.button("❌ Clear Selection", use_container_width=True):
                st.session_state.selected_image_for_edit = None
                st.rerun()
        
        # Prompt Input
        prompt = st.text_area("Enter your prompt", height=150, 
                            placeholder="Describe the image you want to generate...\nFor editing: Describe how you want to change the selected/uploaded image.")
        
        # Image Upload
        uploaded_files = st.file_uploader("Upload Additional Images (Optional)", 
                                          type=['png', 'jpg', 'jpeg', 'webp'], 
                                          accept_multiple_files=True)
        
        generate_btn = st.button("🚀 Generate / Modify", type="primary", use_container_width=True)

    with col2:
        st.subheader("Output")
        
        if generate_btn and prompt:
            with st.spinner("Processing..."):
                # Collect all input images (Selected + Uploaded)
                image_paths = []
                temp_dir = "temp_uploads"
                os.makedirs(temp_dir, exist_ok=True)
                
                # 1. Add selected image from history/gallery
                if st.session_state.selected_image_for_edit:
                    image_paths.append(st.session_state.selected_image_for_edit)
                
                # 2. Add uploaded images
                try:
                    if uploaded_files:
                        for uploaded_file in uploaded_files:
                            file_path = os.path.join(temp_dir, uploaded_file.name)
                            with open(file_path, "wb") as f:
                                f.write(uploaded_file.getbuffer())
                            image_paths.append(file_path)
                    
                    # Generate
                    generated_images = generate_image(
                        prompt=prompt,
                        api_key=API_KEY,
                        image_paths=image_paths if image_paths else None,
                        model_name=model_name,
                        output_prefix="studio_gen"
                    )
                    
                    if generated_images:
                        st.success(f"Successfully generated {len(generated_images)} image(s)!")
                        
                        # Add to history
                        for img_path in generated_images:
                             if img_path not in st.session_state.generated_history:
                                 st.session_state.generated_history.insert(0, img_path)

                        # Display
                        for img_path in generated_images:
                            st.image(img_path, caption=f"Generated: {img_path}", use_container_width=True)
                            
                            col_a, col_b = st.columns(2)
                            with col_a:
                                # Provide download link
                                with open(img_path, "rb") as file:
                                    st.download_button(
                                        label="💾 Download",
                                        data=file,
                                        file_name=os.path.basename(img_path),
                                        mime="image/png",
                                        key=f"dl_{img_path}"
                                    )
                            with col_b:
                                # Edit button
                                if st.button("✏️ Edit this", key=f"edit_{img_path}"):
                                    st.session_state.selected_image_for_edit = img_path
                                    st.rerun()

                    else:
                        st.error("No images were generated. This might be due to safety filters or API errors. Check the terminal logs for details.")
                        
                except Exception as e:
                    st.error(f"An error occurred: {e}")
                finally:
                    # Cleanup temp uploaded files (but keep generated ones!)
                    # We only delete files in temp_dir that we created from uploads
                    if uploaded_files:
                        for uploaded_file in uploaded_files:
                             path = os.path.join(temp_dir, uploaded_file.name)
                             if os.path.exists(path):
                                 os.remove(path)

with tab2:
    st.header("Local Gallery")
    st.write("Images generated in the current directory:")
    
    # List all image files in current directory starting with prefixes we use
    gallery_images = [f for f in os.listdir('.') if os.path.isfile(f) and f.lower().endswith(('.png', '.jpg', '.webp')) and (f.startswith('studio_gen') or f.startswith('gen') or f.startswith('test'))]
    gallery_images.sort(key=lambda x: os.path.getmtime(x), reverse=True)
    
    if gallery_images:
        cols = st.columns(4)
        for idx, img_file in enumerate(gallery_images):
            with cols[idx % 4]:
                st.image(img_file, caption=img_file, use_container_width=True)
                if st.button("✏️ Edit", key=f"gal_edit_{img_file}"):
                    st.session_state.selected_image_for_edit = os.path.abspath(img_file)
                    st.rerun()
    else:
        st.info("No generated images found yet.")
