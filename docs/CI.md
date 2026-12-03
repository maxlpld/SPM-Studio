# Testing SPM Studio

Routine pushes and pull requests run syntax/packaging checks and the focused Linux/Python 3.12 regression suite. Release branches skip this routine workflow, because the release workflow runs the same focused suite on Linux, Windows and macOS (Python 3.12), including installer dry runs, GUI smoke tests, Windows legacy-encoding smoke checks and the critical analysis, plotting and import/export regressions. Publication requires all three to pass.

The complete pytest suite and all eight OS/Python combinations are preserved. Run them in Actions → Tests → Run workflow with full_matrix selected, or use the scheduled weekly run (Sunday 02:20 UTC). The quick suite fails at the first regression and has a 25-minute job timeout, including installation and smoke checks; the full suite retains the 180-minute timeout and reports its slowest tests.

Locally, run python tools/quick_tests.py for the focused suite or python -m pytest for the complete suite. The explicit test list in tools/quick_tests.py should be updated whenever a new critical regression is introduced. Passing the quick suite is not equivalent to passing the entire compatibility matrix.
