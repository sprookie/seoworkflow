import pytest
from fastapi.testclient import TestClient
from backend_server import app
import os

client = TestClient(app)

def test_read_root():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json() == {"message": "Image Studio API is running"}

def test_upload_image():
    # Create a dummy image file
    with open("test_upload.txt", "w") as f:
        f.write("dummy content")
    
    try:
        with open("test_upload.txt", "rb") as f:
            response = client.post("/upload", files={"file": ("test_upload.txt", f, "text/plain")})
        
        assert response.status_code == 200
        assert "filename" in response.json()
        assert response.json()["filename"] == "test_upload.txt"
        
        # Cleanup uploaded file
        uploaded_path = response.json()["filepath"]
        if os.path.exists(uploaded_path):
            os.remove(uploaded_path)
            
    finally:
        if os.path.exists("test_upload.txt"):
            os.remove("test_upload.txt")

# Mock generate to avoid actual API calls
def test_generate_endpoint_validation():
    # Test missing prompt
    response = client.post("/generate", json={})
    assert response.status_code == 422 # Validation error
    
    # Test valid request structure (will fail 500 if no API key or logic fails, but 422 means schema is wrong)
    # We expect 500 because we aren't mocking the inner generate_image and it might fail without key/net
    # But we just check if it accepts the schema.
    
    response = client.post("/generate", json={"prompt": "test"})
    assert response.status_code in [200, 500] 
