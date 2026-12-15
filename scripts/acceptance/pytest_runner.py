"""Run the supported regression runner and read its structured outcomes."""
from dataclasses import dataclass
from pathlib import Path
import subprocess
import sys
import tempfile
from xml.etree import ElementTree


@dataclass(frozen=True)
class PytestRun:
    returncode: int
    output: str
    tests: int
    failures: list[str]
    errors: list[str]
    skipped: int

    @property
    def passed(self):
        return (self.returncode == 0 and self.tests > 0 and not self.skipped
                and not self.failures and not self.errors)


def run_pytest(root, *paths, env=None):
    with tempfile.TemporaryDirectory(prefix='agentrader-pytest-') as folder:
        report = Path(folder) / 'results.xml'
        result = subprocess.run(
            [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider',
             '--junitxml', str(report), *paths],
            cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            encoding='utf-8', errors='replace',
        )
        if not report.is_file():
            return PytestRun(result.returncode or 1, result.stdout, 0, [],
                             ['PYTEST_REPORT_MISSING'], 0)
        cases = ElementTree.parse(report).findall('.//testcase')
        failures, errors = [], []
        skipped = 0
        for case in cases:
            name = '.'.join(filter(None, (case.get('classname'), case.get('name'))))
            name = name.removeprefix('tests.')
            if case.find('failure') is not None:
                failures.append(name)
            if case.find('error') is not None:
                errors.append(name)
            if case.find('skipped') is not None:
                skipped += 1
        return PytestRun(result.returncode, result.stdout, len(cases), failures, errors, skipped)
