import base64
import os
import unittest
from unittest.mock import call, patch

import publish_release


BASE_PROPERTIES = "runTripVersionName=1.0.2\nrunTripVersionCode=11\nother=value\n"
PATCH_PROPERTIES = BASE_PROPERTIES.replace("1.0.2", "1.0.3").replace("=11", "=12")


class PublishReleaseTest(unittest.TestCase):
    def setUp(self):
        options = {
            "GITHUB_REPOSITORY": "ddupg/RunTrip",
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_SHA": "base",
            "RUNTRIP_RELEASE_BUMP": "patch",
        }
        environment = patch.dict(os.environ, options)
        environment.start()
        self.addCleanup(environment.stop)

    def test_version_types_increment_android_code_once(self):
        for bump, name in (("patch", "1.0.3"), ("minor", "1.1.0"), ("major", "2.0.0")):
            with self.subTest(bump=bump):
                tag, updated = publish_release.prepare_version(BASE_PROPERTIES, bump)
                self.assertEqual(tag, f"v{name}")
                self.assertEqual(updated, f"runTripVersionName={name}\nrunTripVersionCode=12\nother=value\n")

    def test_checks_exact_commits_and_replay_does_not_write(self):
        pr = {
            "number": 42,
            "html_url": "https://github.com/ddupg/RunTrip/pull/42",
            "head": {"ref": "release/v1.0.3", "sha": "head", "repo": {"full_name": "ddupg/RunTrip"}},
            "state": "open",
            "merged": False,
        }
        tags = {}
        stage_calls = [
            call("android-ci.yml", "pull_request", "head", "release/v1.0.3"),
            call("android-ci.yml", "push", "merged", "main"),
            call("release.yml", "push", "merged", "v1.0.3"),
        ]

        def github(path, *, method="GET", data=None, query=None):
            if path == "contents/gradle.properties":
                properties = BASE_PROPERTIES if query["ref"] == "base" else PATCH_PROPERTIES
                return {"content": base64.b64encode(properties.encode()), "sha": "blob"}
            if path == "pulls/42/merge":
                self.assertEqual((method, data), ("PUT", {"sha": "head", "merge_method": "squash"}))
                pr.update(merged=True, merge_commit_sha="merged")
                return {"merged": True, "sha": "merged"}
            return {
                "commits/head": {"parents": [{"sha": "base"}], "files": [{"filename": "gradle.properties"}]},
                "pulls/42/files": [{"filename": "gradle.properties"}],
                "git/ref/heads/main": {"object": {"sha": "base"}},
                "releases/tags/v1.0.3": {"tag_name": "v1.0.3"},
            }[path]

        with patch.object(publish_release, "github", side_effect=github) as request, \
                patch.object(publish_release, "get_release_pr", return_value=pr), \
                patch.object(publish_release, "tag_commit", side_effect=tags.get), \
                patch.object(publish_release, "wait_for_workflow") as wait, \
                patch.object(publish_release, "push_tag", side_effect=tags.__setitem__) as push, \
                patch.object(publish_release, "summary"), patch.object(publish_release, "release_summary"):
            wait.side_effect = RuntimeError("PR CI failed")
            with self.assertRaisesRegex(RuntimeError, "PR CI failed"):
                publish_release.main()
            self.assertFalse(pr["merged"])
            push.assert_not_called()

            wait.reset_mock(side_effect=True)
            publish_release.main()
            self.assertEqual(wait.call_args_list, stage_calls)
            push.assert_called_once_with("v1.0.3", "merged")

            request.reset_mock()
            publish_release.main()
            self.assertTrue(all(item.kwargs.get("method", "GET") == "GET" for item in request.call_args_list))
            push.assert_called_once_with("v1.0.3", "merged")

            tags["v1.0.3"] = "wrong"
            with self.assertRaisesRegex(RuntimeError, "points to wrong, expected merged"):
                publish_release.main()
            push.assert_called_once_with("v1.0.3", "merged")

    def test_new_click_on_latest_tag_does_not_open_version_pr(self):
        with patch.object(publish_release, "read_properties", return_value=(BASE_PROPERTIES, "blob")), \
                patch.object(publish_release, "get_release_pr", return_value=None), \
                patch.object(publish_release, "tag_commit", side_effect={"v1.0.2": "base"}.get), \
                patch.object(publish_release, "open_version_pr") as open_pr, \
                patch.object(publish_release, "github", return_value={"tag_name": "v1.0.2"}), \
                patch.object(publish_release, "summary"), patch.object(publish_release, "release_summary") as summary:
            publish_release.main()
            open_pr.assert_not_called()
            summary.assert_called_once_with({"tag_name": "v1.0.2"}, "v1.0.2")
