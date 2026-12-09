"""Upload body limit for the dish import (SEC-F07).

Starlette spools every multipart file part to disk before the handler runs, so the handler's own 5 MB check
only fires after the whole body was received. This ASGI middleware counts the bytes as they arrive and
answers with the import's usual "file too large" result as soon as the limit is passed, without reading on.
`Content-Length` is only a fast path: it can be missing (chunked uploads) or wrong, the running count decides.
"""
import json

from starlette.types import ASGIApp, Message, Receive, Scope, Send


class _BodyTooLarge(Exception):
    pass


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, *, path: str, method: str, limit: int, response_body: dict) -> None:
        self.app = app
        self.path = path
        self.method = method
        self.limit = limit
        self.payload = json.dumps(response_body).encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or self._route_path(scope) != self.path or scope["method"] != self.method:
            await self.app(scope, receive, send)
            return

        declared = dict(scope["headers"]).get(b"content-length")
        if declared is not None and declared.isdigit() and int(declared) > self.limit:
            await self._respond(send)
            return

        received = 0
        exceeded = False

        async def counting_receive() -> Message:
            nonlocal received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.limit:
                    exceeded = True
                    raise _BodyTooLarge()
            return message

        async def guarded_send(message: Message) -> None:
            # FastAPI turns a failure while reading the body into its own 400: once the limit was passed,
            # whatever the app answers is dropped and replaced by the import's "file too large" result.
            if not exceeded:
                await send(message)

        try:
            await self.app(scope, counting_receive, guarded_send)
        except _BodyTooLarge:
            pass
        if exceeded:
            await self._respond(send)

    @staticmethod
    def _route_path(scope: Scope) -> str:
        """The path without the ASGI `root_path` prefix (`uvicorn --root-path /pfx` puts it in scope["path"])."""
        path = scope["path"]
        root = scope.get("root_path") or ""
        if root and path.startswith(root + "/"):
            return path[len(root):]
        return path

    async def _respond(self, send: Send) -> None:
        await send({
            "type": "http.response.start",
            "status": 200,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(self.payload)).encode()),
                        (b"connection", b"close")],
        })
        await send({"type": "http.response.body", "body": self.payload})
