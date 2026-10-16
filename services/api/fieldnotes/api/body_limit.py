import re
from tempfile import SpooledTemporaryFile

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodyLimitMiddleware:
    """Bound actual/chunked bytes before parsing, with a private spooled buffer."""

    def __init__(self, app: ASGIApp, limit: int = 1_000_000, upload_limit: int = 2_065_536) -> None:
        self.app, self.limit, self.upload_limit = app, limit, upload_limit

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] in {"GET", "HEAD", "OPTIONS"}:
            await self.app(scope, receive, send)
            return
        limit = (
            self.upload_limit
            if scope["method"] == "POST"
            and re.fullmatch(
                r"/api/v1/workspaces/[^/]+/(imports|sources/[^/]+/revisions)", scope["path"]
            )
            else self.limit
        )
        with SpooledTemporaryFile(max_size=65536, mode="w+b") as buffer:
            total = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                data = message.get("body", b"")
                total += len(data)
                if total > limit:
                    await JSONResponse(
                        {"error": {"code": "request_too_large"}},
                        status_code=413,
                        headers={"Cache-Control": "private, no-store"},
                    )(scope, receive, send)
                    return
                buffer.write(data)
                if not message.get("more_body", False):
                    break
            buffer.seek(0)
            delivered = 0

            async def bounded_receive() -> Message:
                nonlocal delivered
                if delivered <= total:
                    data = buffer.read(65536)
                    delivered += len(data)
                    more = delivered < total
                    if not more:
                        delivered = total + 1
                    return {"type": "http.request", "body": data, "more_body": more}
                return await receive()

            await self.app(scope, bounded_receive, send)
