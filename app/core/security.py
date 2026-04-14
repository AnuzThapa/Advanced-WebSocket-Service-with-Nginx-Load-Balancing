from datetime import datetime, timedelta, timezone
from typing import Optional, Any
from fastapi import Depends
from jose import JWTError, jwt
import bcrypt
from fastapi import WebSocket, WebSocketDisconnect, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
import logging

from app.core.config import settings

logger = logging.getLogger(__name__)

bearer_scheme = HTTPBearer()


# ──────────────────────────────────────────
# Schemas
# ──────────────────────────────────────────

class TokenData(BaseModel):
    user_id: str
    username: str
    roles: list[str] = []


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


# ──────────────────────────────────────────
# Password utilities  (bcrypt directly, no passlib)
# ──────────────────────────────────────────

def hash_password(password: str) -> str:
    pwd_bytes = password.encode("utf-8")
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        plain_password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


# ──────────────────────────────────────────
# JWT utilities
# ──────────────────────────────────────────

def create_access_token(
    data: dict[str, Any],
    expires_delta: Optional[timedelta] = None
) -> str:
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire, "iat": datetime.now(timezone.utc)})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> TokenData:
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM]
        )
        user_id: str = payload.get("sub")
        username: str = payload.get("username")
        roles: list[str] = payload.get("roles", [])

        if user_id is None or username is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token payload",
            )
        return TokenData(user_id=user_id, username=username, roles=roles)

    except JWTError as e:
        logger.warning(f"JWT decode error: {e}")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )


# ──────────────────────────────────────────
# WebSocket authentication
# ──────────────────────────────────────────

async def authenticate_websocket(websocket: WebSocket) -> TokenData:
    token: Optional[str] = None

    token = websocket.query_params.get("token")

    if not token:
        protocol = websocket.headers.get("sec-websocket-protocol", "")
        parts = [p.strip() for p in protocol.split(",")]
        if len(parts) == 2 and parts[0] == "token":
            token = parts[1]

    if not token:
        await websocket.close(code=4001, reason="Missing authentication token")
        raise WebSocketDisconnect(code=4001)

    try:
        return decode_token(token)
    except HTTPException:
        await websocket.close(code=4003, reason="Invalid or expired token")
        raise WebSocketDisconnect(code=4003)


# ──────────────────────────────────────────
# HTTP dependency
# ──────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)  # type: ignore[assignment]
) -> TokenData:
    return decode_token(credentials.credentials)


def require_roles(*required_roles: str):
    async def _checker(
        credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme)  # type: ignore[assignment]
    ) -> TokenData:
        token_data = decode_token(credentials.credentials)
        if not any(role in token_data.roles for role in required_roles):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {required_roles}",
            )
        return token_data
    return _checker












#     1️⃣ Search Ranking Model
# Rank results by relevance using user signals.
# 🏢 Company: Google Search uses ML to rank billions of pages
# Resume Bullets:
# • Built a learning-to-rank model using LambdaMART on 2M+ query-doc pairs
# • Improved NDCG@10 by 18% over BM25 baseline in offline evaluation
# 2️⃣ Real-Time Content Moderation
# Detect toxic or policy-violating content before it reaches users.
# 🏢 Company: Meta moderates billions of posts using ML classifiers
# Resume Bullets:
# • Fine-tuned DistilBERT on 200K labeled social media posts
# • Achieved 91% precision at <50ms inference latency using ONNX optimization
# 3️⃣ A/B Test Outcome Predictor
# Predict experiment winners faster using ML instead of waiting for statistical significance.
# 🏢 Company: Netflix and Airbnb both use ML-accelerated experimentation
# Resume Bullets:
# • Built a Bayesian inference model to predict A/B test outcomes 40% faster
# • Reduced experiment runtime by 3 weeks average across 12 simulated tests
# 4️⃣ LLM-Powered Code Review Assistant
# Automate first-pass code reviews using a fine-tuned language model.
# 🏢 Company: GitHub Copilot and Google’s internal tools use similar systems
# Resume Bullets:
# • Fine-tuned CodeLlama on 80K PR diffs for bug pattern classification
# • Flagged 73% of known anti-patterns with <8% false positive rate
# 5️⃣ User Intent Classification
# Classify what a user wants to do before they finish typing.
# 🏢 Company: Stripe uses intent models to route support tickets automatically
# Resume Bullets:
# • Trained multi-label NLP classifier on 100K+ support conversations
# • Reduced misrouted tickets by 31%, saving ~4 hours/day of agent time
# 6️⃣ Embedding-Based Semantic Search
# Replace keyword search with vector similarity for smarter retrieval.
# 🏢 Company: Notion, Slack, and LinkedIn all ship semantic search to users
# Resume Bullets:
# • Built RAG pipeline using sentence-transformers + FAISS on 500K documents
# • Improved search relevance score by 29% over TF-IDF in user simulation.
# 7️⃣ Churn Risk Scoring API
# Score every user daily and trigger proactive retention flows.
# 🏢 Company: Duolingo uses ML churn scores to trigger streak-save nudges
# Resume Bullets:
# • Deployed XGBoost churn model as a REST API serving 10K predictions/day
# • Integrated with CRM to trigger retention emails, improving 30-day retention by 14%.
# 8️⃣ Multi-Modal Product Tagging
# Auto-tag e-commerce products using both image and text inputs.
# 🏢 Company: Pinterest and Shopify use vision+NLP pipelines for catalog tagging
# Resume Bullets:
# • Built CLIP-based classifier to auto-tag 1M+ product listings
# • Reduced manual tagging effort by 60% with 89% tag accuracy
# Every bullet follows the same formula:
# What you built → on how much data → metric improvement.
# That’s the template recruiters are scanning for.
# Pick ONE. Build it this weekend. That’s your BigTech resume. See less