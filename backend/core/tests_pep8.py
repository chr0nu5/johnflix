"""
PEP8 Validation Tests
Tests all Python files in the project for PEP8 compliance.
"""

import glob
import os

from django.test import TestCase

try:
    import pycodestyle
except ImportError:
    pycodestyle = None


class Pep8TestCase(TestCase):
    """
    Test all Python files for PEP8 compliance.

    This test suite validates that all .py files follow PEP8 standards,
    excluding migration files and virtual environments.
    """

    def setUp(self):
        """Initialize the vars for the test"""
        self.base_path = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.max_line_length = 120  # Allow longer lines for Django

        # Configure pycodestyle if available
        if pycodestyle:
            self.style = pycodestyle.StyleGuide(
                quiet=True,
                max_line_length=self.max_line_length,
                ignore=["E501", "W503", "E203"],  # Ignore some common Django patterns
            )

    def test_pep8_compliance(self):
        """Should not show any PEP8 errors in Python files"""
        if not pycodestyle:
            self.skipTest(
                "pycodestyle not installed. Install with: pip install pycodestyle"
            )

        errors = []
        files_checked = 0

        # Find all Python files recursively
        for filepath in glob.glob(self.base_path + "/**/*.py", recursive=True):
            # Skip migrations, venv, and __pycache__
            if any(
                skip in filepath
                for skip in ["migrations", "venv", "__pycache__", ".venv"]
            ):
                continue

            # Check file exists and is readable
            if not os.path.isfile(filepath):
                continue

            files_checked += 1

            # Check file for PEP8 compliance
            result = self.style.check_files([filepath])

            if result.total_errors > 0:
                errors.append({"file": filepath, "errors": result.total_errors})

        # Build error message if there are violations
        if errors:
            error_msg = f"\n\n{'=' * 80}\n"
            error_msg += "PEP8 VIOLATIONS FOUND\n"
            error_msg += f"{'=' * 80}\n\n"
            error_msg += f"Total files checked: {files_checked}\n"
            error_msg += f"Files with errors: {len(errors)}\n\n"

            for error in errors:
                error_msg += f"  • {error['file']}: {error['errors']} error(s)\n"

            error_msg += f"\n{'=' * 80}\n"
            error_msg += "Run 'autopep8' to auto-fix most issues:\n"
            error_msg += "  pip install autopep8\n"
            error_msg += "  autopep8 --in-place --recursive /app/\n"
            error_msg += f"{'=' * 80}\n"

            self.fail(error_msg)

        # Success message
        print(
            f"\n✓ PEP8 validation passed: {files_checked} files checked, no violations found"
        )

    def test_specific_files_exist(self):
        """Verify that key Python files exist and are valid"""
        required_files = [
            os.path.join(self.base_path, "manage.py"),
            os.path.join(self.base_path, "core/models.py"),
            os.path.join(self.base_path, "core/views.py"),
        ]

        for filepath in required_files:
            self.assertTrue(os.path.exists(filepath), filepath)
            if os.path.exists(filepath):
                self.assertTrue(
                    os.path.isfile(filepath), f"{filepath} should be a file"
                )

                # Quick syntax check by attempting to compile
                try:
                    with open(filepath, "r", encoding="utf-8") as f:
                        compile(f.read(), filepath, "exec")
                except SyntaxError as e:
                    self.fail(f"Syntax error in {filepath}: {e}")
