"""Probe API readiness from Docker or a Coolify command healthcheck."""

from urllib.request import urlopen


if __name__ == "__main__":
    try:
        urlopen("http://127.0.0.1:8000/health", timeout=3).close()
    except OSError as error:
        raise SystemExit(f"API readiness probe failed: {error}") from None
