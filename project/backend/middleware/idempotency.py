import json

import redis
from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

from backend.config import settings

redis_client = redis.from_url(settings.REDIS_URL)


class IdempotencyMiddleware(BaseHTTPMiddleware):
    """Check Idempotency-Key header on POST/PUT requests.

    If the key was already seen, return the cached response.
    Otherwise, process the request and cache the response.
    """

    async def dispatch(self, request: Request, call_next):
        if request.method not in ("POST", "PUT"):
            return await call_next(request)

        idem_key = request.headers.get("Idempotency-Key")
        if not idem_key:
            return await call_next(request)

        cache_key = f"idempotency:{request.url.path}:{idem_key}"

        # Check cache
        cached = redis_client.get(cache_key)
        if cached:
            data = json.loads(cached)
            return Response(
                content=data["body"],
                status_code=data["status_code"],
                media_type="application/json",
            )

        # Process request
        response = await call_next(request)

        # Cache successful responses
        if 200 <= response.status_code < 300:
            body = b""
            async for chunk in response.body_iterator:
                body += chunk if isinstance(chunk, bytes) else chunk.encode()

            redis_client.setex(
                cache_key,
                settings.IDEMPOTENCY_TTL_SECONDS,
                json.dumps({"status_code": response.status_code, "body": body.decode()}),
            )

            return Response(
                content=body,
                status_code=response.status_code,
                media_type="application/json",
            )

        return response
