"""Promote and verify a previously qualified MovieRAG image pair."""

import argparse
from dataclasses import dataclass
import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

ACTIVE = {"queued", "in_progress"}
FAILED = {"failed", "cancelled", "canceled"}
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
REVISION = re.compile(r"[0-9a-f]{40}")


class ReleaseError(RuntimeError):
    pass


class UnknownMutation(ReleaseError):
    """Coolify may still be applying a request. Inspect before another write."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


URLS = build_opener(ProxyHandler({}), NoRedirect())


def request(url, method="GET", token=None, body=None):
    headers = {
        "Accept": "application/json",
        "Cache-Control": "no-cache",
        "User-Agent": "MovieRAG-Release/1.0",
    }
    if token:
        headers["Authorization"] = "Bearer " + token
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    try:
        with URLS.open(Request(url, data=data, headers=headers, method=method), timeout=12) as result:
            content = result.read()
            return json.loads(content) if content else None
    except HTTPError as error:
        if method != "GET" and error.code >= 500:
            raise UnknownMutation(f"Coolify returned HTTP {error.code} to {method}") from None
        raise ReleaseError(f"{method} returned HTTP {error.code}") from None
    except (OSError, ValueError, URLError):
        error_type = ReleaseError if method == "GET" else UnknownMutation
        raise error_type(f"could not confirm {method}") from None


@dataclass(frozen=True)
class Application:
    uuid: str
    name: str
    repository: str
    port: str
    domain: str | None


class Coolify:
    def __init__(self, base, token):
        if not base.startswith(("http://", "https://")) or not token:
            raise ReleaseError("private Coolify connection is unconfigured")
        self.base = base.rstrip("/") + "/api/v1"
        self.token = token

    def request(self, path, method="GET", body=None):
        return request(self.base + path, method, self.token, body)

    def verify_app(self, app, tag=None):
        if not app.uuid.isalnum():
            raise ReleaseError("invalid application UUID")
        result = self.request(f"/applications/{app.uuid}")
        if not isinstance(result, dict):
            raise ReleaseError(f"invalid application record for {app.name}")
        expected = {
            "uuid": app.uuid, "name": app.name, "build_pack": "dockerimage",
            "docker_registry_image_name": app.repository, "ports_exposes": app.port,
            "health_check_enabled": True, "ports_mappings": None,
        }
        if any(result.get(key) != value for key, value in expected.items()):
            raise ReleaseError(f"saved contract differs for {app.name}")
        if (result.get("fqdn") or "").rstrip("/") != (app.domain or ""):
            raise ReleaseError(f"domain differs for {app.name}")
        saved_tag = result.get("docker_registry_image_tag")
        if not isinstance(saved_tag, str) or not DIGEST.fullmatch(saved_tag.replace("sha256-", "sha256:", 1)):
            raise ReleaseError(f"an immutable image is required for {app.name}")
        if tag is not None and tag != saved_tag:
            raise ReleaseError(f"saved digest differs for {app.name}")
        return saved_tag, result.get("status")

    def require_idle(self, app):
        history = self.request(f"/deployments/applications/{app.uuid}?take=20")
        entries = history.get("deployments") if isinstance(history, dict) else None
        if not isinstance(entries, list) or not all(isinstance(item, dict) for item in entries):
            raise ReleaseError(f"invalid deployment history for {app.name}")
        if any(item.get("status") in ACTIVE for item in entries):
            raise ReleaseError(f"another deployment is active for {app.name}")

    def promote(self, app, tag, changed):
        self.require_idle(app)
        self.request(f"/applications/{app.uuid}", "PATCH", {"docker_registry_image_tag": tag})
        changed.add(app.uuid)
        self.verify_app(app, tag)
        receipt = self.request("/deploy", "POST", {"uuid": app.uuid, "force": False})
        entries = receipt.get("deployments") if isinstance(receipt, dict) else None
        if not isinstance(entries, list) or len(entries) != 1 or not isinstance(entries[0], dict):
            raise UnknownMutation("Coolify did not identify one queued deployment")
        deployment = entries[0]
        uuid = deployment.get("deployment_uuid")
        if deployment.get("resource_uuid") != app.uuid or not isinstance(uuid, str) or not uuid.isalnum():
            raise UnknownMutation("Coolify returned an unexpected deployment identifier")
        print(f"{app.name} deployment {uuid}", flush=True)
        for _ in range(90):
            try:
                result = self.request(f"/deployments/{uuid}")
            except ReleaseError:
                time.sleep(5)
                continue
            if not isinstance(result, dict) or result.get("deployment_uuid") != uuid:
                raise UnknownMutation(f"Coolify could not identify status of {uuid}")
            status = result.get("status")
            if status in FAILED:
                raise ReleaseError(f"{app.name} deployment ended with {status}")
            if status == "finished" and self.verify_app(app, tag)[1] == "running:healthy":
                return
            time.sleep(5)
        raise UnknownMutation(f"could not confirm the end of {app.name} deployment {uuid}")


def public_revision(base):
    api = request(base + "/health")
    web = request(base + "/release.json")
    if not isinstance(api, dict) or not isinstance(web, dict):
        raise ReleaseError("public release response is invalid")
    revision = api.get("revision")
    if api.get("status") != "ok" or not isinstance(revision, str) or not REVISION.fullmatch(revision):
        raise ReleaseError("public API is not ready")
    if web.get("revision") != revision:
        raise ReleaseError("public API and frontend report different revisions")
    return revision


def verify_public(base, expected):
    for _ in range(18):
        try:
            if public_revision(base) == expected:
                response = request(base + "/api/search", "POST", body={"query": "dinosaurs", "limit": 1})
                if isinstance(response, dict) and response.get("results"):
                    return
        except ReleaseError:
            pass
        time.sleep(5)
    raise ReleaseError("public health, revision and semantic search checks did not pass")


def release(client, pairs, public_url, revision):
    previous_revision = public_revision(public_url)
    previous = {}
    changed = set()
    for app, target in pairs:
        previous[app.uuid], status = client.verify_app(app)
        if status != "running:healthy":
            raise ReleaseError(f"{app.name} is not healthy before promotion")
        client.require_idle(app)
    try:
        for app, target in pairs:
            if target != previous[app.uuid]:
                client.promote(app, target, changed)
        verify_public(public_url, revision)
    except UnknownMutation:
        raise
    except ReleaseError:
        if changed:
            print("Restoring the previous image pair", flush=True)
            for app, _ in reversed(pairs):
                if app.uuid in changed:
                    client.promote(app, previous[app.uuid], set())
            verify_public(public_url, previous_revision)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-digest", required=True)
    parser.add_argument("--frontend-digest", required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    if not REVISION.fullmatch(args.revision) or not all(
        DIGEST.fullmatch(value) for value in (args.api_digest, args.frontend_digest)
    ):
        parser.error("an exact commit and two sha256 image digests are required")
    base = os.environ["PRODUCTION_URL"].rstrip("/")
    if base != "https://movierag.grela.dev":
        raise ReleaseError("unexpected public URL")
    client = Coolify(os.environ["COOLIFY_URL"], os.environ["COOLIFY_TOKEN"])
    api = Application(os.environ["COOLIFY_API_UUID"], "movierag-api", "ghcr.io/szczepangrela/movie-rag", "8000", None)
    web = Application(os.environ["COOLIFY_FRONTEND_UUID"], "movierag-frontend",
                      "ghcr.io/szczepangrela/movie-rag-frontend", "8080", base)
    release(client, [(api, args.api_digest.replace(":", "-")), (web, args.frontend_digest.replace(":", "-"))],
            base, args.revision)
    print(f"Production API and frontend report {args.revision}")


if __name__ == "__main__":
    try:
        main()
    except (ReleaseError, KeyError) as error:
        sys.exit(f"Release stopped: {error}")
