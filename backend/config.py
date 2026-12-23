import os

from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("GOOGLE_API_KEY")

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    allow_insecure_dev_secret = os.getenv("ALLOW_INSECURE_DEV_SECRET", "").lower() in {"1", "true", "yes"}
    if allow_insecure_dev_secret:
        print("WARNING: SECRET_KEY not set; using temporary random SECRET_KEY.")
        SECRET_KEY = os.urandom(32).hex()
    else:
        raise RuntimeError("SECRET_KEY not set in .env")

ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 30
REFRESH_TOKEN_EXPIRE_DAYS = 7

LANGGRAPH_URL = os.getenv("LANGGRAPH_URL", "http://localhost:8123")
LANGGRAPH_API_KEY = os.getenv("LANGGRAPH_API_KEY")

# 内部服务间调用凭证（独立于 LLM API Key，禁止回退到 OPENROUTER_API_KEY）
# 生产环境必须显式配置强随机值；未配置时 /generate-internal 一律拒绝服务。
INTERNAL_SERVICE_TOKEN = os.getenv("INTERNAL_SERVICE_TOKEN")

# 社媒 OAuth / 第三方 Token 加密密钥（Fernet urlsafe-base64 32 字节密钥，支持逗号分隔多 key 轮换）
# 生成方式：python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
TOKEN_ENCRYPTION_KEY = os.getenv("TOKEN_ENCRYPTION_KEY")

REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379/0")

AWS_REGION = os.getenv("AWS_REGION")
S3_BUCKET = os.getenv("S3_BUCKET")
S3_PRESIGN_EXPIRES_SECONDS = int(os.getenv("S3_PRESIGN_EXPIRES_SECONDS", "300"))

_raw_cors_origins = os.getenv("CORS_ORIGINS", "http://localhost:5173")
CORS_ORIGINS = [o.strip() for o in _raw_cors_origins.split(",") if o.strip()]

SQLALCHEMY_DATABASE_URL = (
    os.getenv("POSTGRES_URI")
    or os.getenv("DATABASE_URL")
    or "sqlite:///./seoworkflow.db"
)

UPLOAD_DIR = "uploaded_images"
GENERATED_DIR = "generated_images"
