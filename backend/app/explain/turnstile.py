import httpx


async def verify_turnstile(
    secret: str,
    token: str,
    remoteip: str,
    *,
    verify_url: str,
    hostname: str | None = None,
    action: str | None = None,
    client: httpx.AsyncClient | None = None,
) -> bool:
    if not 0 < len(token) <= 2048:
        return False
    owns = client is None
    if client is None:
        client = httpx.AsyncClient(timeout=5.0)
    try:
        resp = await client.post(
            verify_url,
            data={"secret": secret, "response": token, "remoteip": remoteip},
        )
        resp.raise_for_status()
        data = resp.json()
        return (
            isinstance(data, dict)
            and data.get("success") is True
            and (hostname is None or data.get("hostname") == hostname)
            and (action is None or data.get("action") == action)
        )
    except (httpx.HTTPError, ValueError):
        return False
    finally:
        if owns:
            await client.aclose()
