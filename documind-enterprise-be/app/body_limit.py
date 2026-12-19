from starlette.types import ASGIApp, Message, Receive, Scope, Send


class BodySizeLimitMiddleware:
    """Reject request bodies above a limit before FastAPI parses them.

    FastAPI reads multipart bodies (and spools files to disk) before route
    dependencies such as authentication run, so the limit has to live here.
    """

    def __init__(self, app: ASGIApp, max_body_bytes: int, default_max_bytes: int) -> None:
        self.app = app
        self.upload_max = max_body_bytes
        self.default_max = default_max_bytes

    def _limit_for(self, scope: Scope) -> int:
        path: str = scope.get("path", "")
        method: str = scope.get("method", "")
        if method == "POST" and path.rstrip("/").endswith("/documents"):
            return self.upload_max
        return self.default_max

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        limit = self._limit_for(scope)
        for name, value in scope.get("headers", []):
            if name == b"content-length":
                try:
                    declared = int(value)
                except ValueError:
                    declared = 0
                if declared > limit:
                    await _reject(send)
                    return

        received = 0
        rejected = False

        async def limited_receive() -> Message:
            nonlocal received, rejected
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    rejected = True
                    raise _BodyTooLarge
            return message

        response_started = False

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if rejected:
                # The app turned our signal into its own error (for example a
                # 400 from the multipart parser); answer with a clear 413 instead.
                if not response_started:
                    response_started = True
                    await _reject(send)
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, tracking_send)
        except _BodyTooLarge:
            if not response_started:
                await _reject(send)
        except Exception:
            if rejected and not response_started:
                await _reject(send)
                return
            raise


class _BodyTooLarge(Exception):
    pass


async def _reject(send: Send) -> None:
    body = '{"detail":"Dữ liệu gửi lên vượt quá giới hạn cho phép."}'.encode()
    await send(
        {
            "type": "http.response.start",
            "status": 413,
            "headers": [
                (b"content-type", b"application/json; charset=utf-8"),
                (b"content-length", str(len(body)).encode()),
                (b"connection", b"close"),
            ],
        }
    )
    await send({"type": "http.response.body", "body": body})
