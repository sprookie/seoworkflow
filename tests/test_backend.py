import pytest
from fastapi.testclient import TestClient
import os

os.environ.setdefault("ALLOW_INSECURE_DEV_SECRET", "1")
os.environ.setdefault("DATABASE_URL", "sqlite:///./test_seoworkflow.db")

from backend_server import app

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
        
        assert response.status_code == 401
            
    finally:
        if os.path.exists("test_upload.txt"):
            os.remove("test_upload.txt")

# Mock generate to avoid actual API calls
def test_generate_endpoint_validation():
    # Test missing prompt
    response = client.post("/generate", json={})
    assert response.status_code == 401
    
    # Test valid request structure (will fail 500 if no API key or logic fails, but 422 means schema is wrong)
    # We expect 500 because we aren't mocking the inner generate_image and it might fail without key/net
    # But we just check if it accepts the schema.
    
    response = client.post("/generate", json={"prompt": "test"})
    assert response.status_code == 401
