from urllib.parse import quote

import httpx


class CoordinatorAPIError(Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        detail: str | None = None,
    ):
        self.status_code = status_code
        self.message = message
        self.detail = detail
        super().__init__(message)


class CoordinatorClient:
    def __init__(
        self,
        base_url: str,
        timeout: float = 10.0,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout

    @staticmethod
    def _record_path(table: str, partition_key: str) -> str:
        return (
            f"/v1/tables/{quote(table, safe='')}"
            f"/records/{quote(partition_key, safe='')}"
        )

    async def _request(
        self,
        method: str,
        path: str,
        **kwargs,
    ):
        try:
            async with httpx.AsyncClient(
                base_url=self.base_url,
                timeout=self.timeout,
            ) as client:
                response = await client.request(
                    method,
                    path,
                    **kwargs,
                )
        except httpx.TimeoutException as exc:
            raise CoordinatorAPIError(
                503,
                "Coordinator timeout",
                "Coordinator did not respond in time.",
            ) from exc
        except httpx.RequestError as exc:
            raise CoordinatorAPIError(
                503,
                "Coordinator unavailable",
                "Could not connect to Coordinator.",
            ) from exc

        if response.is_error:
            try:
                payload = response.json()
            except ValueError:
                payload = {}

            message = (
                payload.get("title")
                or payload.get("message")
                or "Coordinator request failed."
            )
            detail = payload.get("detail")

            raise CoordinatorAPIError(
                response.status_code,
                str(message),
                str(detail) if detail is not None else None,
            )

        if response.status_code == 204:
            return None

        try:
            return response.json()
        except ValueError as exc:
            raise CoordinatorAPIError(
                502,
                "Invalid Coordinator response",
                "Coordinator returned a non-JSON response.",
            ) from exc

    async def exists(
        self,
        table: str,
        partition_key: str,
    ) -> dict:
        return await self._request(
            "GET",
            self._record_path(table, partition_key) + "/exists",
        )

    async def create(
        self,
        table: str,
        partition_key: str,
        content: dict,
    ) -> dict:
        return await self._request(
            "POST",
            self._record_path(table, partition_key),
            json={"value": content},
        )

    async def read(
        self,
        table: str,
        partition_key: str,
    ) -> dict:
        return await self._request(
            "GET",
            self._record_path(table, partition_key),
        )

    async def delete(
        self,
        table: str,
        partition_key: str,
    ) -> None:
        await self._request(
            "DELETE",
            self._record_path(table, partition_key),
        )
