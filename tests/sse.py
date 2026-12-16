"""Минимальный ASGI-клиент для проверки SSE-потоков.

``httpx`` с ``ASGITransport`` ждёт полного завершения ответа, поэтому
бесконечный поток через него не прочитать. Здесь приложение вызывается
напрямую по протоколу ASGI: сообщения ``send`` попадают в очередь, а
отключение клиента имитируется сообщением ``http.disconnect`` из
``receive``.
"""

import asyncio
from dataclasses import dataclass

from httpx import Headers


@dataclass
class SseEvent:
    """Одно server-sent событие: имя (может отсутствовать) и данные."""

    event: str | None
    data: str


class EventStream:
    """Открытый SSE-поток. Используется как ``async with``.

    При выходе из блока клиент «отключается», и контекст ждёт, пока
    приложение завершит обработку запроса. Если при этом в приложении
    возникло исключение, оно будет проброшено в тест.
    """

    def __init__(self, app, path: str, headers: dict[str, str]) -> None:
        self._app = app
        self._path = path
        self._headers = headers
        self._messages: asyncio.Queue[dict] = asyncio.Queue()
        self._disconnect = asyncio.Event()
        self._task: asyncio.Task | None = None
        self.status: int | None = None
        self.content_type: str | None = None

        self.closed = False

        self.keep_alives = 0

    async def _call_app(self) -> None:
        """Запускает приложение с ручными ``receive``/``send``."""
        scope = {
            "type": "http",
            "asgi": {"version": "3.0", "spec_version": "2.3"},
            "http_version": "1.1",
            "method": "GET",
            "scheme": "http",
            "path": self._path,
            "raw_path": self._path.encode(),
            "query_string": b"",
            "root_path": "",
            "headers": [
                (name.lower().encode(), value.encode())
                for name, value in self._headers.items()
            ],
            "client": ("testclient", 50000),
            "server": ("testserver", 80),
        }

        async def receive():

            await self._disconnect.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body":
                if not message.get("more_body"):
                    self.closed = True
                elif message.get("body", b"").startswith(b":"):
                    self.keep_alives += 1
            await self._messages.put(message)

        await self._app(scope, receive, send)

    async def __aenter__(self) -> "EventStream":
        self._task = asyncio.create_task(self._call_app())
        start = await asyncio.wait_for(self._messages.get(), timeout=5)
        assert start["type"] == "http.response.start"
        self.status = start["status"]
        self.content_type = Headers(start["headers"]).get("content-type")
        return self

    async def __aexit__(self, *exc_info) -> None:
        self._disconnect.set()
        await asyncio.wait_for(self._task, timeout=5)

    async def next_event(self, timeout: float = 5.0) -> SseEvent:
        """Ждёт следующее событие; комментарии keep-alive пропускаются.

        Поднимает ``TimeoutError``, если за ``timeout`` секунд ничего не
        пришло — например, когда поток закрылся или тестируется «ничего не
        должно прийти».
        """
        while True:
            try:
                message = await asyncio.wait_for(self._messages.get(), timeout)
            except TimeoutError:
                state = "закрыт" if self.closed else "молчит"
                raise TimeoutError(
                    f"SSE-поток {state}: событий за {timeout} с нет"
                ) from None
            assert message["type"] == "http.response.body", message
            block = message.get("body", b"").decode()
            if not block or block.startswith(":"):
                continue
            event, data = None, ""
            for line in block.splitlines():
                if line.startswith("event:"):
                    event = line[len("event:") :].strip()
                elif line.startswith("data:"):
                    data += line[len("data:") :].strip()
            return SseEvent(event, data)
