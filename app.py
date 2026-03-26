import streamlit as st
import os
import asyncio
import json
from dotenv import load_dotenv
from seoworkflow.utils.image_gen import generate_image
from seoworkflow.graph import run_once

# Load environment variables
load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")

st.set_page_config(page_title="SEO Workflow & Image Studio", layout="wide")

st.title("🤖 AI SEO Workflow & Image Studio")

# Sidebar for navigation
page = st.sidebar.selectbox("Choose Mode", ["Image Studio", "SEO Workflow"])

if page == "Image Studio":
    st.header("🎨 Image Generation Studio")
    
    if not API_KEY:
        st.error("GOOGLE_API_KEY not found in .env")
        st.stop()

    col1, col2 = st.columns([1, 1])

    with col1:
        st.subheader("Input")
        
        # Prompt Input
        prompt = st.text_area("Enter your prompt", height=100, placeholder="Describe the image you want to generate...")
        
        # Image Upload
        uploaded_files = st.file_uploader("Upload Images (Optional - for editing/composition)", 
                                          type=['png', 'jpg', 'jpeg', 'webp'], 
                                          accept_multiple_files=True)
        
        generate_btn = st.button("Generate Image", type="primary")

    with col2:
        st.subheader("Output")
        
        if generate_btn and prompt:
            with st.spinner("Generating image..."):
                # Save uploaded files temporarily
                image_paths = []
                if uploaded_files:
                    temp_dir = "temp_uploads"
                    os.makedirs(temp_dir, exist_ok=True)
                    for uploaded_file in uploaded_files:
                        file_path = os.path.join(temp_dir, uploaded_file.name)
                        with open(file_path, "wb") as f:
                            f.write(uploaded_file.getbuffer())
                        image_paths.append(file_path)
                
                # Generate
                try:
                    generated_images = generate_image(
                        prompt=prompt,
                        api_key=API_KEY,
                        image_paths=image_paths if image_paths else None,
                        output_prefix="streamlit_gen"
                    )
                    
                    if generated_images:
                        for img_path in generated_images:
                            st.image(img_path, caption=f"Generated: {img_path}", use_container_width=True)
                            
                            # Provide download link
                            with open(img_path, "rb") as file:
                                btn = st.download_button(
                                    label="Download Image",
                                    data=file,
                                    file_name=os.path.basename(img_path),
                                    mime="image/png"
                                )
                    else:
                        st.error("No images were generated. Check the console/logs.")
                        
                except Exception as e:
                    st.error(f"An error occurred: {e}")
                
                # Cleanup temp files
                if image_paths:
                    for p in image_paths:
                        try:
                            os.remove(p)
                        except:
                            pass

elif page == "SEO Workflow":
    st.header("📝 SEO Blog Generation Workflow")
    
    with st.form("workflow_form"):
        col1, col2 = st.columns(2)
        with col1:
            product_name = st.text_input("Product Name", value="Yieryi")
            main_keyword = st.text_input("Main Keyword", value="便携智能土壤检测仪")
            country = st.text_input("Target Country", value="US")
        with col2:
            language = st.selectbox("Language", ["en", "zh"], index=0)
            priority = st.selectbox("Priority", ["Normal", "High"], index=0)
            
        submitted = st.form_submit_button("Start Workflow")
        
    if submitted:
        input_data = {
            "client_id": "streamlit-client",
            "product_name": product_name,
            "main_keyword": main_keyword,
            "country": country,
            "language": language,
            "priority": priority,
        }
        
        st.info("Workflow started... This may take a few minutes.")
        
        # Run workflow
        status_container = st.empty()
        
        try:
            # Create an event loop for async run
            result = asyncio.run(run_once(input_data))
            
            st.success("Workflow Completed!")
            
            # Display Results
            st.subheader("Generated Content")
            
            if result.get("final_topic"):
                st.write(f"**Topic:** {result['final_topic'].get('title')}")
            
            # Display Images
            if result.get("generated_images"):
                st.subheader("Generated Images")
                for img in result["generated_images"]:
                    st.image(img, use_container_width=True)
            
            # Display Article
            final_article = result.get("final_article")
            if final_article:
                with st.expander("View Final Article", expanded=True):
                    st.markdown(final_article)
            else:
                st.warning("No final article found.")
                
            # Display Logs
            with st.expander("Execution Logs"):
                st.write(result.get("logs"))
                
        except Exception as e:
            st.error(f"Workflow failed: {e}")

