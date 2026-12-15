"""The dependency licence gate in tools/license_check.py (used by CI and the release workflow)."""

import importlib.util
import json
from pathlib import Path

_spec = importlib.util.spec_from_file_location("license_check", Path(__file__).parents[1] / "tools" / "license_check.py")
lc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(lc)


def test_permissive_and_weak_copyleft_pass():
    for text in ["MIT", "Apache-2.0", "BSD-3-Clause AND 0BSD AND MIT", "MPL-2.0; Mozilla Public License 2.0 (MPL 2.0)",
                 "GNU Library or Lesser General Public License (LGPL); LGPL", "ISC License; ISC License (ISCL)"]:
        assert lc.licence_verdict(text) == lc.ALLOW, text


def test_strong_copyleft_fails():
    for text in ["GPL-3.0-only", "GNU General Public License v3 (GPLv3)", "AGPL-3.0", "MIT; GPL-2.0", "SSPL-1.0"]:
        assert lc.licence_verdict(text) == lc.DENY, text


def test_or_is_a_choice_and_unknown_needs_review():
    assert lc.licence_verdict("MIT OR GPL-2.0") == lc.ALLOW
    assert lc.licence_verdict("Apache-2.0 AND GPL-2.0") == lc.DENY
    assert lc.licence_verdict("UNKNOWN") == lc.REVIEW
    assert lc.licence_verdict("Other/Proprietary License") == lc.REVIEW


def test_main_fails_on_gpl_and_unreviewed(tmp_path, monkeypatch):
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    ok = tmp_path / "ok.json"
    ok.write_text(json.dumps([{"Name": "a", "Version": "1", "License": "MIT"}]))
    bad = tmp_path / "bad.cdx.json"
    bad.write_text(json.dumps({"components": [{"name": "b", "version": "2", "licenses": [{"license": {"id": "GPL-3.0-only"}}]},
                                              {"name": "c", "version": "3"}]}))
    reviewed = tmp_path / "reviewed.cdx.json"
    reviewed.write_text(json.dumps({"components": [{"name": "Microsoft.ML.OnnxRuntime", "version": "1"}]}))
    assert lc.main(["--pip-licenses", str(ok)]) == 0
    assert lc.main(["--pip-licenses", str(ok), "--cyclonedx", str(bad)]) == 1
    assert lc.main(["--cyclonedx", str(reviewed)]) == 0
