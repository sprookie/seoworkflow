import os
import shutil
import base64
import requests
from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, Integer, String, DateTime, ForeignKey
from sqlalchemy.orm import sessionmaker, declarative_base, Session, relationship
from passlib.context import CryptContext
from jose import JWTError, jwt

import httpx
from seoworkflow.utils.image_gen import generate_image
# from seoworkflow.graph import workflow  # Removed: Direct graph usage
# from langgraph.checkpoint.memory import MemorySaver # Removed: Memory checkpointer
# from langgraph.types import Command
from seoworkflow.state import BlogState
# from seoworkflow.adapters.llm_client import get_client # Maybe kept for other utils?
from langgraph_sdk import get_client as get_langgraph_client

# Load environment variables
load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")
SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-should-be-in-env") # Use env var
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30  # Short-lived access token
REFRESH_TOKEN_EXPIRE_DAYS = 7     # Long-lived refresh token
LANGGRAPH_URL = os.getenv("LANGGRAPH_URL", "http://localhost:8123") # Default to local dev server

# --- LangGraph Client Setup ---
# We no longer compile the graph locally. We connect to the deployed LangGraph server.
lg_client = get_langgraph_client(url=LANGGRAPH_URL)

# --- Database Setup ---
SQLALCHEMY_DATABASE_URL = "sqlite:///./seoworkflow.db"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

# Models
class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    hashed_password = Column(String)
    
    threads = relationship("Thread", back_populates="user")
    images = relationship("Image", back_populates="user")
    social_connections = relationship("SocialConnection", back_populates="user")

class Thread(Base):
    __tablename__ = "threads"
    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(String, unique=True, index=True) # LangGraph Thread ID
    user_id = Column(Integer, ForeignKey("users.id"))
    product_name = Column(String)
    app_type = Column(String, default="seo_blog") # "seo_blog" or "linkedin"
    model_provider = Column(String, default="deepseek") # "deepseek", "google", "openai"
    status = Column(String, default="active")
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="threads")

class Image(Base):
    __tablename__ = "images"
    id = Column(Integer, primary_key=True, index=True)
    filepath = Column(String)
    prompt = Column(String)
    user_id = Column(Integer, ForeignKey("users.id"))
    created_at = Column(DateTime, default=datetime.utcnow)
    
    user = relationship("User", back_populates="images")

class SocialConnection(Base):
    __tablename__ = "social_connections"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    platform = Column(String) # "linkedin", "instagram"
    access_token = Column(String)
    refresh_token = Column(String, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    account_id = Column(String, nullable=True) # Platform specific user ID
    account_name = Column(String, nullable=True)
    
    user = relationship("User", back_populates="social_connections")

Base.metadata.create_all(bind=engine)

# --- Auth Setup ---
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
# Workaround for passlib + bcrypt >= 4.0 removed as we downgraded
# import passlib.handlers.bcrypt
# passlib.handlers.bcrypt.bcrypt.setting_rounds = 12

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

def verify_password(plain_password, hashed_password):
    return pwd_context.verify(plain_password, hashed_password)

def get_password_hash(password):
    return pwd_context.hash(password)

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "type": "access"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def create_refresh_token(data: dict):
    to_encode = data.copy()
    expire = datetime.utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({"exp": expire, "type": "refresh"})
    encoded_jwt = jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)
    return encoded_jwt

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

async def get_current_user(token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
    return user

# --- App Setup ---
app = FastAPI(title="SEO Workflow Backend", version="2.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Directories
UPLOAD_DIR = "uploaded_images"
GENERATED_DIR = "generated_images"
os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(GENERATED_DIR, exist_ok=True)

# Pydantic Models
class UserCreate(BaseModel):
    username: str
    password: str

class Token(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str

class RefreshTokenRequest(BaseModel):
    refresh_token: str

class GenerateRequest(BaseModel):
    prompt: str
    model_name: Optional[str] = "google/gemini-3-pro-image-preview"
    input_images: Optional[List[str]] = []

class ThreadCreate(BaseModel):
    thread_id: str
    product_name: str
    app_type: Optional[str] = "seo_blog"
    model_provider: Optional[str] = "deepseek"

class ThreadResponse(BaseModel):
    id: int
    thread_id: str
    product_name: str
    app_type: str
    model_provider: str
    status: str
    created_at: datetime

# --- Routes ---

@app.post("/auth/register")
def register(user: UserCreate, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if db_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    hashed_password = get_password_hash(user.password)
    db_user = User(username=user.username, hashed_password=hashed_password)
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return {"username": db_user.username}

@app.post("/token", response_model=Token)
async def login_for_access_token(form_data: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    access_token = create_access_token(data={"sub": user.username})
    refresh_token = create_refresh_token(data={"sub": user.username})
    return {"access_token": access_token, "refresh_token": refresh_token, "token_type": "bearer"}

@app.post("/auth/refresh", response_model=Token)
async def refresh_token(request: RefreshTokenRequest, db: Session = Depends(get_db)):
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(request.refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        token_type: str = payload.get("type")
        if username is None or token_type != "refresh":
            raise credentials_exception
    except JWTError:
        raise credentials_exception
    
    user = db.query(User).filter(User.username == username).first()
    if user is None:
        raise credentials_exception
        
    access_token = create_access_token(data={"sub": user.username})
    # Rotate refresh token (optional, but good practice)
    new_refresh_token = create_refresh_token(data={"sub": user.username})
    
    return {"access_token": access_token, "refresh_token": new_refresh_token, "token_type": "bearer"}

@app.get("/users/me")
async def read_users_me(current_user: User = Depends(get_current_user)):
    return {"username": current_user.username, "id": current_user.id}

# --- Thread Management ---
@app.get("/api/threads", response_model=List[ThreadResponse])
def get_user_threads(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.query(Thread).filter(Thread.user_id == current_user.id).order_by(Thread.created_at.desc()).all()

@app.post("/api/threads")
def create_user_thread(thread_in: ThreadCreate, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Check limit
    active_count = db.query(Thread).filter(Thread.user_id == current_user.id, Thread.status == "active").count()
    if active_count >= 3:
         raise HTTPException(status_code=400, detail="Maximum 3 active threads allowed")
    
    db_thread = Thread(
        thread_id=thread_in.thread_id,
        user_id=current_user.id,
        product_name=thread_in.product_name,
        app_type=thread_in.app_type,
        model_provider=thread_in.model_provider,
        status="active"
    )
    db.add(db_thread)
    db.commit()
    db.refresh(db_thread)
    return db_thread

@app.delete("/api/threads/{thread_id}")
def delete_thread(thread_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db_thread = db.query(Thread).filter(Thread.thread_id == thread_id, Thread.user_id == current_user.id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    
    db.delete(db_thread)
    db.commit()
    return {"status": "deleted"}

# --- Image Studio ---
@app.post("/upload")
async def upload_image(file: UploadFile = File(...), current_user: User = Depends(get_current_user)):
    try:
        # Save file
        file_path = os.path.join(UPLOAD_DIR, f"user_{current_user.id}_{file.filename}")
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        
        return {"filename": file.filename, "filepath": os.path.abspath(file_path)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/generate")
async def generate(request: GenerateRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not API_KEY:
        raise HTTPException(status_code=500, detail="API Key not configured on server")

    try:
        # Filter out empty paths
        valid_images = [p for p in request.input_images if p and os.path.exists(p)]
        
        generated_files = generate_image(
            prompt=request.prompt,
            api_key=API_KEY,
            image_paths=valid_images,
            model_name=request.model_name,
            output_prefix=os.path.join(GENERATED_DIR, f"u{current_user.id}_gen")
        )
        
        if not generated_files:
            raise HTTPException(status_code=500, detail="Failed to generate images")
            
        # Record in DB
        paths = []
        for p in generated_files:
            abs_path = os.path.abspath(p)
            paths.append(abs_path)
            db_img = Image(filepath=abs_path, prompt=request.prompt, user_id=current_user.id)
            db.add(db_img)
        db.commit()

        return {"images": paths}
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/gallery")
def get_user_gallery(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    images = db.query(Image).filter(Image.user_id == current_user.id).order_by(Image.created_at.desc()).all()
    return [img.filepath for img in images]

@app.get("/image/{filename}")
async def get_image(filename: str):
    # Security check: prevent directory traversal
    if ".." in filename or filename.startswith("/") or filename.startswith("\\"):
         raise HTTPException(status_code=400, detail="Invalid filename")
    
    # Check in allowed dirs
    possible_paths = [
        filename,
        os.path.join(UPLOAD_DIR, filename),
        os.path.join(GENERATED_DIR, filename)
    ]
    
    for p in possible_paths:
        if os.path.exists(p):
            return FileResponse(p)
    
    # Try to match basename if full path was stored
    # This is a bit hacky, better to store relative paths
    if os.path.isabs(filename) and os.path.exists(filename):
         return FileResponse(filename)

    raise HTTPException(status_code=404, detail="Image not found")

# --- Social Auth Routes ---

@app.get("/auth/linkedin/url")
def linkedin_auth_url():
    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    redirect_uri = "http://localhost:5173/settings/callback/linkedin"
    scope = "w_member_social openid profile email" # w_member_social for posting
    state = "random_state_string" # Should be random
    url = f"https://www.linkedin.com/oauth/v2/authorization?response_type=code&client_id={client_id}&redirect_uri={redirect_uri}&state={state}&scope={scope}"
    return {"url": url}

@app.post("/auth/linkedin/callback")
async def linkedin_callback(code: str = Form(...), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client_id = os.getenv("LINKEDIN_CLIENT_ID")
    client_secret = os.getenv("LINKEDIN_CLIENT_SECRET")
    redirect_uri = "http://localhost:5173/settings/callback/linkedin"
    
    # Exchange code for token
    token_url = "https://www.linkedin.com/oauth/v2/accessToken"
    data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": redirect_uri,
        "client_id": client_id,
        "client_secret": client_secret
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.post(token_url, data=data)
        if resp.status_code != 200:
             raise HTTPException(status_code=400, detail=f"LinkedIn token failed: {resp.text}")
        token_data = resp.json()
        
    access_token = token_data.get("access_token")
    expires_in = token_data.get("expires_in")
    expires_at = datetime.utcnow() + timedelta(seconds=expires_in)
    
    # Save to DB
    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "linkedin").first()
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="linkedin")
        db.add(conn)
    
    conn.access_token = access_token
    conn.expires_at = expires_at
    conn.account_name = "Linked Account" # Ideally fetch profile info to get name
    db.commit()
    
    return {"status": "connected"}

@app.get("/auth/instagram/url")
def instagram_auth_url():
    # Using Facebook Login for Instagram Graph API
    client_id = os.getenv("INSTAGRAM_CLIENT_ID") # Facebook App ID
    redirect_uri = "http://localhost:5173/settings/callback/instagram"
    scope = "instagram_basic,instagram_content_publish,pages_show_list,pages_read_engagement"
    state = "random_state_string"
    url = f"https://www.facebook.com/v18.0/dialog/oauth?client_id={client_id}&redirect_uri={redirect_uri}&state={state}&scope={scope}"
    return {"url": url}

@app.post("/auth/instagram/callback")
async def instagram_callback(code: str = Form(...), current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    client_id = os.getenv("INSTAGRAM_CLIENT_ID")
    client_secret = os.getenv("INSTAGRAM_CLIENT_SECRET")
    redirect_uri = "http://localhost:5173/settings/callback/instagram"
    
    # Exchange code for token
    token_url = "https://graph.facebook.com/v18.0/oauth/access_token"
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "client_secret": client_secret,
        "code": code
    }
    
    async with httpx.AsyncClient() as client:
        resp = await client.get(token_url, params=params)
        if resp.status_code != 200:
             raise HTTPException(status_code=400, detail=f"Instagram token failed: {resp.text}")
        token_data = resp.json()
        
    access_token = token_data.get("access_token")
    
    # Save to DB
    conn = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id, SocialConnection.platform == "instagram").first()
    if not conn:
        conn = SocialConnection(user_id=current_user.id, platform="instagram")
        db.add(conn)
    
    conn.access_token = access_token
    conn.account_name = "Instagram Account" # Ideally fetch profile
    db.commit()
    
    return {"status": "connected"}

@app.get("/api/social/connections")
def get_social_connections(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    conns = db.query(SocialConnection).filter(SocialConnection.user_id == current_user.id).all()
    return [{"platform": c.platform, "connected": True, "account_name": c.account_name} for c in conns]

# --- Workflow Routes ---

class WorkflowStartRequest(BaseModel):
    thread_id: str
    product_name: str
    main_keyword: str
    country: str
    language: str
    priority: str = "普通"
    user_revision_prompt: Optional[str] = None
    model_provider: Optional[str] = "deepseek"
    app_type: Optional[str] = "seo_blog"
    # LinkedIn
    linkedin_competitors: Optional[List[str]] = None
    target_audience_persona: Optional[str] = None
    # Auto Image
    auto_generate_images: bool = False

class WorkflowResumeRequest(BaseModel):
    thread_id: str
    final_article: str

class WorkflowStopRequest(BaseModel):
    thread_id: str

@app.post("/workflow/start")
async def start_workflow(req: WorkflowStartRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Verify thread exists and belongs to user
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    if db_thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Update status
    db_thread.status = "running"
    db.commit()
    
    input_state = {
        "product_name": req.product_name,
        "main_keyword": req.main_keyword,
        "country": req.country,
        "language": req.language,
        "priority": req.priority,
        "user_revision_prompt": req.user_revision_prompt,
        "model_provider": req.model_provider,
        "app_type": req.app_type,
        "linkedin_competitors": req.linkedin_competitors,
        "target_audience_persona": req.target_audience_persona,
        "auto_generate_images": req.auto_generate_images,
    }
    
    # --- LangGraph SDK Integration ---
    # We call the remote LangGraph server instead of local execution
    # This is non-blocking (background run)
    
    assistant_id = "seo_workflow" # Assuming the graph is registered as this name in langgraph.json
    
    # Find the assistant (optional, but good for robustness)
    assistants = await lg_client.assistants.search(limit=10)
    target_assistant = None
    for a in assistants:
        # In local dev, the graph_id matches the key in langgraph.json
        if a['graph_id'] == "seo_workflow": 
            target_assistant = a
            break
            
    if not target_assistant:
         # Fallback or create if not exists (in a real scenario, we might create it here)
         # For now, assume the first one is correct if search fails by name
         if assistants:
             target_assistant = assistants[0]
         else:
             raise HTTPException(status_code=500, detail="No AI Assistants found on LangGraph Server")

    assistant_id = target_assistant['assistant_id']

    # Create a run
    # Note: We pass the thread_id. LangGraph Server will create the thread if it doesn't exist.
    # HOWEVER, to be safe and avoid race conditions or 404s on immediate state fetch,
    # we explicitly check/create the thread first.
    try:
        # Check if thread exists
        await lg_client.threads.get(thread_id=req.thread_id)
    except Exception:
        # Thread likely doesn't exist, create it
        try:
            # Note: if_exists="do_nothing" is the default or common behavior, but explicit create is safer
            await lg_client.threads.create(thread_id=req.thread_id, if_exists="do_nothing")
        except Exception as create_exc:
            print(f"Warning: Failed to create thread {req.thread_id}: {create_exc}")
            # Fallthrough, runs.create might handle it or fail

    run = await lg_client.runs.create(
        thread_id=req.thread_id,
        assistant_id=assistant_id,
        input=input_state,
        multitask_strategy="reject" # Or "enqueue"
    )
    
    return {"status": "started", "run_id": run['run_id'], "thread_id": req.thread_id}

@app.get("/workflow/state/{thread_id}")
async def get_workflow_state(thread_id: str, current_user: User = Depends(get_current_user)):
    try:
        # Check if thread exists first to avoid 404 noise logs if possible, 
        # but get_state will throw if not found anyway.
        state = await lg_client.threads.get_state(thread_id)
        
        # Format for frontend
        next_steps = state.get("next", [])
        values = state.get("values", {})
        tasks = state.get("tasks", [])
        
        interrupt_value = None
        if tasks:
            for task in tasks:
                 if task.get("interrupts"):
                     interrupt_value = task["interrupts"][0].get("value")
                     break
        
        return {
            "values": values,
            "next": next_steps,
            "interrupt": interrupt_value
        }
    except Exception as e:
        # Thread might not exist yet or other error
        # If 404, it means thread hasn't been created in LangGraph yet (maybe run hasn't started)
        error_msg = str(e)
        if "404" in error_msg:
             return {"values": {}, "next": [], "interrupt": None, "status": "not_found"}
             
        return {"values": {}, "next": [], "interrupt": None, "error": error_msg}

@app.post("/workflow/resume")
async def resume_workflow(req: WorkflowResumeRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Verify thread exists and belongs to user
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    if db_thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    # Update status
    db_thread.status = "running"
    db.commit()

    # Resume the thread with the final_article in state
    try:
        # Check if thread exists in LangGraph
        try:
            await lg_client.threads.get(thread_id=req.thread_id)
        except Exception:
            # If for some reason it doesn't exist, create it (though it should exist if we are resuming)
            await lg_client.threads.create(thread_id=req.thread_id, if_exists="do_nothing")

        # Update state with the edited article
        await lg_client.threads.update_state(
            thread_id=req.thread_id,
            values={"final_article": req.final_article}
        )
        
        # Trigger the next step (resume from interrupt)
        # In LangGraph SDK, we just create a run with input=None to continue
        await lg_client.runs.create(
            thread_id=req.thread_id,
            assistant_id="seo_workflow",
            input=None 
        )
        
        return {"status": "resumed"}
    except Exception as e:
        print(f"Error resuming workflow: {e}")
        db_thread.status = "error"
        db.commit()
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/workflow/stop")
async def stop_workflow(req: WorkflowStopRequest, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    # Verify thread exists and belongs to user
    db_thread = db.query(Thread).filter(Thread.thread_id == req.thread_id).first()
    if not db_thread:
        raise HTTPException(status_code=404, detail="Thread not found")
    if db_thread.user_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not authorized")
    
    try:
        # 1. Get all active runs for this thread
        runs = await lg_client.runs.list(thread_id=req.thread_id)
        active_runs = [r for r in runs if r.get("status") in ["running", "pending"]]
        
        # 2. Cancel each active run
        for run in active_runs:
            run_id = run.get("run_id") or run.get("id")
            if run_id:
                await lg_client.runs.cancel(thread_id=req.thread_id, run_id=run_id)
        
        # 3. Update DB status
        db_thread.status = "stopped"
        db.commit()
        
        return {"status": "stopped", "cancelled_runs": len(active_runs)}
    except Exception as e:
        print(f"Error stopping workflow: {e}")
        raise HTTPException(status_code=500, detail=str(e))

if __name__ == "__main__":
    import uvicorn
    # Use 127.0.0.1 for better Windows compatibility in browsers
    print("Server starting... Open http://localhost:8000 in your browser to verify.")
    uvicorn.run(app, host="127.0.0.1", port=8000)
