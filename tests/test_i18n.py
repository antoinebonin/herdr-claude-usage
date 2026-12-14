"""Tests de i18n.py (catalogue et choix de la langue).

Lancer : python3 -m unittest discover -s tests
"""

import os
import string
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import i18n  # noqa: E402


def _fields(text):
    return sorted((f, spec) for _, f, spec, _ in string.Formatter().parse(text) if f is not None)


class CatalogueTest(unittest.TestCase):
    def test_every_message_is_complete_and_consistent(self):
        for key, texts in i18n.MESSAGES.items():
            self.assertEqual(len(texts), len(i18n.LANGUAGES), key)
            self.assertTrue(all(texts), key)
            # Les textes à accolades littérales ne sont pas des gabarits.
            if not key.endswith("_help"):
                self.assertEqual({str(_fields(x)) for x in texts}, {str(_fields(texts[0]))}, key)

    def test_column_headers_fit(self):
        for key, texts in i18n.MESSAGES.items():
            if key.startswith("col_"):
                for text in texts:
                    self.assertLessEqual(len(text), 9, text)
        for text in i18n.MESSAGES["weekdays"]:
            self.assertEqual(len(text.split()), 7)


class DetectTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Path(self.tmp.name) / "config.toml"
        patcher = mock.patch.dict(os.environ, {"HOME": self.tmp.name, "XDG_CONFIG_HOME": self.tmp.name,
                                               "CLAUDE_USAGE_CONFIG": str(self.config)}, clear=True)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_system_locale(self):
        for env, expected in (({"LANG": "es_ES.UTF-8"}, "es"), ({"LANG": "de_DE.UTF-8"}, "en"),
                              ({"LANG": "es_ES", "LC_MESSAGES": "fr_CA"}, "fr"),
                              ({"LANG": "fr_FR", "LC_ALL": "en_US.UTF-8"}, "en")):
            with mock.patch.dict(os.environ, env):
                self.assertEqual(i18n.detect(), expected, env)

    def test_macos_fallback_without_locale(self):
        run = mock.Mock(return_value=mock.Mock(stdout='(\n    "es-ES",\n    "en-ES"\n)\n'))
        with mock.patch.object(i18n.subprocess, "run", run), mock.patch.object(i18n.sys, "platform", "darwin"):
            self.assertEqual(i18n.detect(), "es")
            with mock.patch.dict(os.environ, {"LANG": "C.UTF-8"}):
                self.assertEqual(i18n.detect(), "es")
        with mock.patch.object(i18n.sys, "platform", "linux"):
            self.assertEqual(i18n.detect(), "en")

    def test_user_preference(self):
        os.environ["LANG"] = "fr_FR.UTF-8"
        self.assertEqual(i18n.detect("es"), "es")
        self.assertEqual(i18n.detect("auto"), "fr")
        with mock.patch.object(i18n.sys, "stderr"):
            self.assertEqual(i18n.detect("klingon"), "fr")
        os.environ["CLAUDE_USAGE_LANG"] = "en"
        self.assertEqual(i18n.detect("es"), "en")

    @unittest.skipIf(i18n.tomllib is None, "Python 3.11+ requis")
    def test_config_file(self):
        os.environ["LANG"] = "fr_FR.UTF-8"
        self.config.write_text('language = "es"\n')
        self.assertEqual(i18n.detect(), "es")


if __name__ == "__main__":
    unittest.main()
