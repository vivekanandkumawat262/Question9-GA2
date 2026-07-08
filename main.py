from fastapi import FastAPI, Header, HTTPException, Response, Request
from fastapi.responses import JSONResponse


from fastapi.middleware.cors import CORSMiddleware
from typing import Optional
import uuid
import time
import base64
import json

app = FastAPI()

# -----------------------------
# CORS
# -----------------------------

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET","POST","OPTIONS"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)



# -----------------------------
# Rate Limiter
# -----------------------------
@app.middleware("http")
async def rate_limit(request, call_next):

    # Don't rate limit preflight requests
    if request.method == "OPTIONS":
        return await call_next(request)

    # Only rate limit GET /orders
    if request.method != "GET" or request.url.path != "/orders":
        return await call_next(request)

    client = request.headers.get("X-Client-Id")

    if not client:
        return await call_next(request)

    now = time.time()

    if client not in client_requests:
        client_requests[client] = []

    # Keep only requests from last 10 seconds
    client_requests[client] = [
        t for t in client_requests[client]
        if now - t < WINDOW
    ]

    # 16th request should fail
    if len(client_requests[client]) >= RATE_LIMIT:
        retry = max(
            1,
            int(WINDOW - (now - client_requests[client][0])) + 1
        )


        return JSONResponse(
            status_code=429,
            content={
                "detail": "Rate limit exceeded"
            },
            headers={
                "Retry-After": str(retry)
            }
        )

    client_requests[client].append(now)

    return await call_next(request)
 

# -----------------------------
# Configuration
# -----------------------------
TOTAL_ORDERS = 56
RATE_LIMIT = 15
WINDOW = 10  # seconds

# -----------------------------
# Fake catalog
# -----------------------------
orders = [
    {
        "id": i,
        "item": f"Item {i}"
    }
    for i in range(1, TOTAL_ORDERS + 1)
]

# -----------------------------
# Storage
# -----------------------------
idempotency_store = {}
client_requests = {}

# -----------------------------
# Idempotent POST
# -----------------------------
@app.post("/orders")
def create_order(
    response: Response,
    idempotency_key: Optional[str] = Header(
        None,
        alias="Idempotency-Key"
    ),
):
    if not idempotency_key:
        raise HTTPException(
            status_code=400,
            detail="Missing Idempotency-Key"
        )

    # Existing order
    if idempotency_key in idempotency_store:
        response.status_code = 200
        return idempotency_store[idempotency_key]

    # Create new order
    order = {
        "id": str(uuid.uuid4()),
        "status": "created",
        "item": "New Order"
    }

    idempotency_store[idempotency_key] = order

    response.status_code = 201
    return order


# -----------------------------
# Cursor Pagination
# -----------------------------
@app.get("/orders")
def list_orders(
    limit: int = 10,
    cursor: Optional[str] = None
):

    start = 0

    if cursor:
        try:
            decoded = json.loads(
                base64.b64decode(cursor).decode()
            )
            start = decoded["start"]

        except Exception:
            raise HTTPException(
                status_code=400,
                detail="Invalid cursor"
            )

    end = min(start + limit, TOTAL_ORDERS)

    items = orders[start:end]

    next_cursor = None

    if end < TOTAL_ORDERS:
        next_cursor = base64.b64encode(
            json.dumps(
                {
                    "start": end
                }
            ).encode()
        ).decode()

    return {
        "items": items,
        "next_cursor": next_cursor
    }

