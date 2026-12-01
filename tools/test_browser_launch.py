#!/usr/bin/env python3
"""浏览器启动回归测试，无需安装 Chromium。"""
import os
import unittest
from unittest.mock import Mock, patch

import _platform


class BrowserLaunchTests(unittest.TestCase):
    def setUp(self):
        self.playwright = Mock()
        env = patch.dict(os.environ, clear=True)
        env.start()
        self.addCleanup(env.stop)

    def test_uses_managed_chromium(self):
        for platform in ("darwin", "linux", "win32"):
            with self.subTest(platform=platform), patch.object(_platform.sys, "platform", platform):
                self.playwright.reset_mock()
                browser = _platform.launch_chromium(self.playwright, timeout=5000)
                self.playwright.chromium.launch.assert_called_once_with(headless=True, timeout=5000)
                self.assertIs(browser, self.playwright.chromium.launch.return_value)

    def test_propagates_original_failure_without_retrying(self):
        failure = RuntimeError("Chromium startup failed")
        self.playwright.chromium.launch.side_effect = failure
        with self.assertRaises(RuntimeError) as raised:
            _platform.launch_chromium(self.playwright)
        self.assertIs(raised.exception, failure)
        self.playwright.chromium.launch.assert_called_once_with(headless=True)

    def test_uses_configured_executable(self):
        os.environ["DECKSTAGE_CHROMIUM_EXECUTABLE"] = "configured-chromium"
        _platform.launch_chromium(self.playwright)
        self.playwright.chromium.launch.assert_called_once_with(
            headless=True, executable_path="configured-chromium"
        )

    def test_macos_codex_headless_launch(self):
        os.environ["CODEX_SANDBOX_NETWORK_DISABLED"] = "1"
        args = ["--disable-dev-shm-usage"]
        with patch.object(_platform.sys, "platform", "darwin"):
            _platform.launch_chromium(self.playwright, args=args)
        self.playwright.chromium.launch.assert_called_once_with(
            headless=True,
            args=["--single-process", "--no-zygote", "--disable-gpu", "--in-process-gpu", *args],
        )
        self.assertEqual(args, ["--disable-dev-shm-usage"])

    def test_compatibility_flags_only_apply_to_macos_headless(self):
        os.environ["CODEX_SANDBOX_NETWORK_DISABLED"] = "1"
        for platform, headless in (("darwin", False), ("win32", True), ("linux", True)):
            with self.subTest(platform=platform, headless=headless), patch.object(
                _platform.sys, "platform", platform
            ):
                self.playwright.reset_mock()
                _platform.launch_chromium(self.playwright, headless=headless)
                self.playwright.chromium.launch.assert_called_once_with(headless=headless)


if __name__ == "__main__":
    unittest.main()
