"""Stop reading an upload that is far over the size limit (REQ-ERR-04).

The exact limit is applied to the file itself in the route, after parsing, because the request
body is slightly larger than the file (multipart framing). This middleware only guarantees the
server never keeps reading an unbounded body: once the body exceeds the limit plus a small
allowance for that framing, it answers 413 and stops.
"""

import json

from starlette.types import ASGIApp, Receive, Scope, Send

from app.settings import get_settings

FRAMING_ALLOWANCE = 1024 * 1024  # bytes of multipart framing and other form fields we tolerate

BODY = json.dumps(
    {"error": {"code": "FILE_TOO_LARGE", "message": "The upload exceeds the size limit."}}
).encode()


class BodyTooLarge(Exception):
    pass


class UploadLimitMiddleware:
    def __init__(self, app: ASGIApp, path: str) -> None:
        self.app = app
        self.path = path

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] != self.path:
            await self.app(scope, receive, send)
            return

        limit = get_settings().max_upload_bytes + FRAMING_ALLOWANCE
        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > limit:
            await self._reject(send)
            return

        received = 0
        started = False

        async def counting_receive() -> dict:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge
            return message

        async def tracking_send(message: dict) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, counting_receive, tracking_send)
        except BodyTooLarge:
            if not started:
                await self._reject(send)

    @staticmethod
    async def _reject(send: Send) -> None:
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(BODY)).encode()),
                    (b"connection", b"close"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": BODY})
