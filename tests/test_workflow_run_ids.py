#!/usr/bin/env python3
"""Ticket 006 workflow tests: pinned run-ID defaults, pre-agent persistence
of dispatch overrides as the next defaults, and confirmation that the
predeclared map-products upload step exists with no new post-agent steps.

The persistence behaviour is tested functionally: the exact Python block
embedded in the workflow step is extracted and run against a copy of the
workflow file in a tempdir with override IDs in the environment.
Runnable with: python3 -m unittest discover -s tests -v
"""
import os
import re
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WORKFLOW = os.path.join(ROOT, ".github/workflows/opencode.yml")
# Defaults as persisted by the Ticket 006 run (the pinned inputs for
# Ticket 007: source 53010516666, landcover 53104845426).
EXPECTED_DEFAULTS = {"source_bundle_run_id": "53010516666",
                     "landcover_bundle_run_id": "53104845426",
                     "building_bundle_run_id": "53132730721"}
# red-dust-building-source-bundle is the predeclared Ticket 007 upload step
# (added by the preparatory commit before dispatch, not during the agent run).
EXPECTED_UPLOAD_NAMES = {
    "red-dust-landcover-source-bundle", "red-dust-map-audit",
    "red-dust-geographic-map-products", "geodata-opencode-log",
    "red-dust-building-source-bundle", "red-dust-runtime-world",
    "red-dust-android-debug-apk",
}


def _text():
    with open(WORKFLOW, encoding="utf-8") as f:
        return f.read()


def _default_for(text, input_name):
    m = re.search(rf"      {re.escape(input_name)}:\n(?:.*\n)*?\s+default: '([0-9]+)'", text)
    return m.group(1) if m else None


def _persistence_script(text):
    start = text.index("Persist selected bundle run IDs as next dispatch defaults")
    block = text[start:start + 4000]
    m = re.search(r"<<'PY'\n(.*?)\n\s+PY\n", block, re.S)
    if not m:
        raise AssertionError("persistence python block not found")
    # Dedent the YAML-indented script (10 spaces) to column 0.
    lines = m.group(1).splitlines()
    stripped = [ln[10:] if ln.startswith(" " * 10) else ln for ln in lines]
    return "\n".join(stripped) + "\n"


class RunIdDefaultsTest(unittest.TestCase):
    def test_defaults_populated_with_pinned_ids(self):
        text = _text()
        for name, want in EXPECTED_DEFAULTS.items():
            self.assertEqual(want, _default_for(text, name), name)

    def test_persistence_step_precedes_agent(self):
        text = _text()
        persist = text.index("name: Persist selected bundle run IDs as next dispatch defaults")
        agent = text.index("name: Execute geographic ticket and publish checkpoints")
        self.assertLess(persist, agent)

    def test_override_becomes_next_default_functionally(self):
        text = _text()
        script = _persistence_script(text)
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir = os.path.join(tmp, ".github/workflows")
            os.makedirs(wf_dir)
            wf_path = os.path.join(wf_dir, "opencode.yml")
            with open(wf_path, "w") as f:
                f.write(text)
            with open(os.path.join(tmp, "persist.py"), "w") as f:
                f.write(script)
            env = {**os.environ, "SOURCE_RUN_ID": "999000111",
                   "LANDCOVER_RUN_ID": "999000222", "BUILDING_RUN_ID": "999000333"}
            proc = subprocess.run([sys.executable, "persist.py"], cwd=tmp,
                                  capture_output=True, text=True, env=env, timeout=60)
            self.assertEqual(0, proc.returncode, proc.stdout + proc.stderr)
            updated = open(wf_path, encoding="utf-8").read()
        self.assertEqual("999000111", _default_for(updated, "source_bundle_run_id"))
        self.assertEqual("999000222", _default_for(updated, "landcover_bundle_run_id"))
        self.assertEqual("999000333", _default_for(updated, "building_bundle_run_id"))
        # Unrelated defaults untouched.
        self.assertIn("default: opencode/muse-ember-1.1-free", updated)

    def test_persistence_rejects_non_numeric(self):
        text = _text()
        script = _persistence_script(text)
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir = os.path.join(tmp, ".github/workflows")
            os.makedirs(wf_dir)
            with open(os.path.join(wf_dir, "opencode.yml"), "w") as f:
                f.write(text)
            with open(os.path.join(tmp, "persist.py"), "w") as f:
                f.write(script)
            env = {**os.environ, "SOURCE_RUN_ID": "abc", "LANDCOVER_RUN_ID": "123",
                   "BUILDING_RUN_ID": "456"}
            proc = subprocess.run([sys.executable, "persist.py"], cwd=tmp,
                                  capture_output=True, text=True, env=env, timeout=60)
            self.assertNotEqual(0, proc.returncode)


class MapProductsArtifactTest(unittest.TestCase):
    def test_predeclared_map_products_step_unchanged(self):
        text = _text()
        self.assertEqual(1, text.count("name: red-dust-geographic-map-products"))
        for path in ("data/derived/**", "qgis/**", "artifacts/**", "docs/reports/**"):
            self.assertIn(path, text)

    def test_no_new_post_agent_upload_steps(self):
        text = _text()
        names = set(re.findall(r"uses: actions/upload-artifact@v4\n\s+with:\n\s+name: (\S+)", text))
        self.assertEqual(EXPECTED_UPLOAD_NAMES, names)

    def test_workflow_passes_selected_ids_to_persistence(self):
        text = _text()
        block = text[text.index("name: Persist selected bundle run IDs"):][:800]
        self.assertIn("SOURCE_RUN_ID: ${{ steps.source.outputs.run_id }}", block)
        self.assertIn("LANDCOVER_RUN_ID: ${{ steps.landcover.outputs.run_id }}", block)
        self.assertIn("BUILDING_RUN_ID: ${{ steps.buildings.outputs.run_id }}", block)

    def test_persistence_rejects_non_numeric_building_id(self):
        text = _text()
        script = _persistence_script(text)
        with tempfile.TemporaryDirectory() as tmp:
            wf_dir = os.path.join(tmp, ".github/workflows")
            os.makedirs(wf_dir)
            wf_path = os.path.join(wf_dir, "opencode.yml")
            with open(wf_path, "w") as f:
                f.write(text)
            with open(os.path.join(tmp, "persist.py"), "w") as f:
                f.write(script)
            env = {**os.environ, "SOURCE_RUN_ID": "123", "LANDCOVER_RUN_ID": "456",
                   "BUILDING_RUN_ID": "abc"}
            proc = subprocess.run([sys.executable, "persist.py"], cwd=tmp,
                                  capture_output=True, text=True, env=env, timeout=60)
            self.assertNotEqual(0, proc.returncode)


class BuildingBundleWorkflowTest(unittest.TestCase):
    """Ticket 008: the building bundle restore is mandatory, exact-run,
    verified before the agent, and persisted as the next default."""

    def test_building_input_required_and_default_pinned(self):
        text = _text()
        start = text.index("      building_bundle_run_id:")
        block = text[start:start + 400]
        self.assertIn("required: true", block)
        self.assertIn("default: '53132730721'", block)

    def test_exact_artifact_download_from_selected_run(self):
        text = _text()
        self.assertIn("name: red-dust-building-source-bundle", text)
        dl = text[text.index("name: Download exact building source bundle"):]
        self.assertIn("run-id: ${{ steps.buildings.outputs.run_id }}", dl[:600])

    def test_restore_paths_and_verification_before_agent(self):
        text = _text()
        restore = text.index("name: Restore and verify building source bundle")
        agent = text.index("name: Execute geographic ticket and publish checkpoints")
        self.assertLess(restore, agent)
        block = text[restore:agent]
        self.assertIn("data/raw/buildings", block)
        self.assertIn("scripts/verify_building_bundle.py --root . --manifest "
                      "data/building-source-manifest.json", block)
        self.assertIn("data/building_bundle_consumption.json", block)
        self.assertIn("GITHUB_STEP_SUMMARY", block)

    def test_building_validation_is_numeric_and_mandatory(self):
        text = _text()
        vpos = text.index("name: Validate building bundle run ID")
        block = text[vpos:vpos + 800]
        self.assertIn("building_bundle_run_id must be numeric", block)
        # no conditional skip on the building restore steps
        dpos = text.index("name: Download exact building source bundle")
        dblock = text[dpos:dpos + 500]
        self.assertNotIn("if: inputs.building_bundle_run_id", dblock)

    def test_runtime_world_upload_step_predeclared(self):
        text = _text()
        self.assertIn("name: red-dust-runtime-world", text)
        self.assertIn("artifacts/runtime_world/runtime-manifest.json", text)
        self.assertIn("scripts/verify_runtime_export.py --root . --manifest "
                      "artifacts/runtime_world/runtime-manifest.json", text)

    def test_android_apk_verification_precedes_upload(self):
        # Ticket 009: verify (package, ABI, signature, hash, metadata)
        # must run BEFORE the upload step, upload gated on its success,
        # 90-day retention, artifact name exact.
        text = _text()
        verify = text.index("name: Verify Android debug APK for publication (Ticket 009)")
        upload = text.index("name: Upload Android debug APK (Ticket 009)")
        agent = text.index("name: Execute geographic ticket and publish checkpoints")
        self.assertLess(agent, verify)
        self.assertLess(verify, upload)
        vblock = text[verify:upload]
        for needle in ("godot/build/red-dust-debug.apk", "org.reddust.harare",
                       "arm64-v8a", "apksigner", "build-metadata.json",
                       "sha256"):
            self.assertIn(needle, vblock, needle)
        ublock = text[upload:upload + 800]
        self.assertIn("name: red-dust-android-debug-apk", ublock)
        self.assertIn("retention-days: 90", ublock)
        self.assertIn("steps.android_apk.outcome == 'success'", ublock)
        self.assertIn("steps.agent.outcome == 'success'", ublock)


if __name__ == "__main__":
    unittest.main()
