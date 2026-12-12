import unittest
from unittest.mock import patch

from coolify_release import Application, ReleaseError, UnknownMutation, main, release, request


class Client:
    def __init__(self, fail_at=None, failure=None):
        self.fail_at = fail_at
        self.failure = failure
        self.updates = []

    def verify_app(self, app):
        return "prior-" + app.uuid, "running:healthy"

    def require_idle(self, app):
        pass

    def promote(self, app, tag, changed):
        self.updates.append((app.uuid, tag))
        if (app.uuid, tag) == self.fail_at:
            raise self.failure
        changed.add(app.uuid)


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.api = Application("api", "movierag-api", "api-image", "8000", None)
        self.web = Application("web", "movierag-frontend", "web-image", "8080", None)
        self.pair = [(self.api, "new-api"), (self.web, "new-web")]

    @patch("coolify_release.URLS.open")
    def test_public_probe_uses_release_client_identity(self, open_url):
        response = open_url.return_value.__enter__.return_value
        response.read.return_value = b'{"status":"ok"}'
        self.assertEqual(request("https://movierag.grela.dev/health"), {"status": "ok"})
        (sent,), _ = open_url.call_args
        self.assertEqual(sent.get_header("User-agent"), "MovieRAG-Release/1.0")

    @patch("coolify_release.release")
    def test_command_uses_canonical_frontend_domain_and_internal_port(self, promote):
        domain = "https://movierag.grela.dev"
        env = {"PRODUCTION_URL": domain, "COOLIFY_URL": "http://coolify.invalid:8000",
               "COOLIFY_TOKEN": "test", "COOLIFY_API_UUID": "api", "COOLIFY_FRONTEND_UUID": "frontend"}
        digest = "sha256:" + "a" * 64
        argv = ["coolify_release.py", "--revision", "b" * 40, "--api-digest", digest, "--frontend-digest", digest]
        with patch.dict("os.environ", env, clear=True), patch("sys.argv", argv), patch("builtins.print"):
            main()
        _, pair, _, _ = promote.call_args.args
        self.assertIsNone(pair[0][0].domain)
        self.assertEqual((pair[1][0].domain, pair[1][0].port), (domain, "8080"))

    @patch("coolify_release.verify_public")
    @patch("coolify_release.public_revision", return_value="previous")
    def test_promotes_and_verifies_both_images(self, _revision, verify):
        client = Client()
        release(client, self.pair, "https://example.test", "candidate")
        self.assertEqual(client.updates, [("api", "new-api"), ("web", "new-web")])
        verify.assert_called_once_with("https://example.test", "candidate")

    @patch("coolify_release.verify_public")
    @patch("coolify_release.public_revision", return_value="previous")
    def test_restores_api_when_frontend_deploy_is_rejected(self, _revision, verify):
        client = Client(("web", "new-web"), ReleaseError("rejected"))
        with self.assertRaisesRegex(ReleaseError, "rejected"):
            release(client, self.pair, "https://example.test", "candidate")
        self.assertEqual(client.updates, [("api", "new-api"), ("web", "new-web"), ("api", "prior-api")])
        verify.assert_called_once_with("https://example.test", "previous")

    @patch("coolify_release.public_revision", return_value="previous")
    def test_stops_writes_if_coolify_state_is_unknown(self, _revision):
        client = Client(("web", "new-web"), UnknownMutation("unconfirmed"))
        with self.assertRaises(UnknownMutation):
            release(client, self.pair, "https://example.test", "candidate")
        self.assertEqual(client.updates, [("api", "new-api"), ("web", "new-web")])
