"""Fast, explicit release regression suite; the full pytest suite is retained separately.

Run from any directory with the project's test dependencies installed:
    python tools/quick_tests.py
"""
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# Include every regression for v0.0.26, the original calibration's end-to-end
# tests, the actual recap export integration, and basic readers/render/export,
# packaging and Windows encoding regressions. Expensive unrelated editor
# and theme workflows remain in the weekly/manual full suite.
TESTS = [
    "tests/test_axis_calibration_patch.py",
    "tests/test_calibration_options_v0026.py",
    "tests/test_module_integration.py",
    "tests/test_v0011_line_delete_calibration.py",
    "tests/test_v0021_calibration_and_export_size.py",
    "tests/test_v005_settings_library_literature.py::test_recap_folder_is_chosen_by_the_user",
    "tests/test_v005_settings_library_literature.py::test_recap_folder_names_are_cleaned",
    "tests/test_v006_windows_text_encoding.py",
    "tests/test_v12_sxm_trace_and_script_repair.py",
    "tests/test_v080_export_parity_and_design.py",
    "tests/test_geometry.py",
    "tests/test_reader_binary.py",
    "tests/test_readers.py",
    "tests/test_processing.py",
    "tests/test_export.py",
    "tests/test_registry.py",
    "tests/test_v002_packaging_regressions.py",
    "tests/test_v005_release_install_compat.py",
    "tests/test_windows_installer_python_handle.py",
    # v0.0.38: the Export button end to end (the Windows report), the AI panel, the repository rules
    "tests/test_v0038_export_end_to_end.py",
    "tests/test_v0038_ai_panel.py",
    "tests/test_v0038_repository_rules.py",
    # v0.0.39: editable figures, presets, the Auto switch, the Figure editor
    "tests/test_v0039_figures.py",
    "tests/test_v0039_molecule_orientation.py",
    "tests/test_v0039_data_workspace_resume.py",
    # v0.0.43: Bias-Z spectroscopy, scripts that need no scan
    "tests/test_v0043_bias_z_spectroscopy.py",
]

if __name__ == "__main__":
    # Fail immediately on a real regression. No ignored exit codes or xfails.
    raise SystemExit(subprocess.call(
        [sys.executable, "-X", "faulthandler", "-m", "pytest", "-q", "-x",
         "-rs", "--durations=15", *TESTS], cwd=ROOT))
