"""The test-quality auditor must recognize only actual inline Python launches."""

import pytest

from scripts.audit_test_quality import audit_source


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            """import subprocess, sys\ndef test_x():\n subprocess.run([sys.executable, "-c", "import app"])\n assert True""",
            False,
        ),
        (
            """import subprocess, sys, textwrap\ndef test_x():\n script = textwrap.dedent("import app")\n subprocess.run([sys.executable, "-c", script])\n assert True""",
            False,
        ),
        (
            """import subprocess, sys\ndef run_script(code):\n subprocess.run([sys.executable, "-c", code])\ndef test_x():\n run_script("from infrastructure.logging import HOPEFXLogger")\n assert True""",
            False,
        ),
        (
            """import subprocess, sys\ndef test_x():\n script = "import app"\n subprocess.run([sys.executable, "-c", "print(1)"])\n assert script""",
            True,
        ),
        (
            """import subprocess, sys\ndef test_x():\n subprocess.run([sys.executable, "-c", "print('import app')"])\n assert True""",
            True,
        ),
        ("""import subprocess\ndef test_x():\n subprocess.run(["echo", "-c", "import app"])\n assert True""", True),
        ("""def run_script(code):\n return code\ndef test_x():\n assert run_script("import app")""", True),
        (
            """import subprocess, sys, textwrap\ndef run_script(code):\n subprocess.run([sys.executable, "-c", textwrap.dedent(code)])\ndef test_x():\n run_script("import app")\n assert True""",
            False,
        ),
        (
            """import subprocess, sys\ndef test_x():\n code = "import app"\n code = "print(1)"\n subprocess.run([sys.executable, "-c", code])\n assert True""",
            True,
        ),
        (
            """import subprocess, sys\ndef run_script(code):\n code = "print(1)"\n subprocess.run([sys.executable, "-c", code])\ndef test_x():\n run_script("import app")\n assert True""",
            True,
        ),
        (
            """import subprocess, sys\ndef test_x():\n subprocess.run([sys.executable, "-c", "import os"])\n assert True""",
            True,
        ),
        (
            """import subprocess, sys\ndef test_x():\n subprocess.run([sys.executable, "-c", "import app\\ninvalid !"])\n assert True""",
            True,
        ),
    ],
)
def test_inline_script_detection(source, expected):
    findings = audit_source("tests/example.py", source)
    assert any(f.kind == "NO-PRODUCTION" for f in findings) is expected
