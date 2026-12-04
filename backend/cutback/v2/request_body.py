import asyncio

from starlette.requests import ClientDisconnect

from .projects import Problem


async def read_json(request, limit, limit_error):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise Problem(415, "JSON_REQUIRED")
    data = bytearray()
    try:
        async with asyncio.timeout(5):
            async for chunk in request.stream():
                if len(data) + len(chunk) > limit:
                    raise Problem(413, limit_error)
                data.extend(chunk)
    except (TimeoutError, ClientDisconnect):
        raise Problem(408, "INCOMPLETE_REQUEST") from None
    return data
