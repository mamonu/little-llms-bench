"""Trusted subprocess entry point for collecting and grading qtest checks."""
import json
import os
from pathlib import Path
import sys
import unittest


def flatten(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from flatten(item)
        else:
            yield item


def main():
    collect = sys.argv[1] == '--collect'
    output = Path(sys.argv[2] if collect else sys.argv[1])
    suite = unittest.defaultTestLoader.discover('.', pattern='_verify_*.py', top_level_dir='.')
    data = {'discovered': [test.id() for test in flatten(suite)], 'outcomes': {}}

    def save():
        staging = output.with_suffix('.tmp')
        staging.write_text(json.dumps(data), encoding='utf-8')
        os.replace(staging, output)

    save()
    if collect:
        return bool(unittest.defaultTestLoader.errors)

    class Results(unittest.TextTestResult):
        def record(self, test, status, detail=''):
            data['outcomes'][test.id()] = {'status': status, 'detail': detail[-4000:]}
            save()

        def addSuccess(self, test):
            super().addSuccess(test)
            self.record(test, 'pass')

        def addFailure(self, test, err):
            super().addFailure(test, err)
            self.record(test, 'fail', self._exc_info_to_string(err, test))

        def addError(self, test, err):
            super().addError(test, err)
            self.record(test, 'error', self._exc_info_to_string(err, test))

        def addSkip(self, test, reason):
            super().addSkip(test, reason)
            self.record(test, 'skipped', reason)

        def addExpectedFailure(self, test, err):
            super().addExpectedFailure(test, err)
            self.record(test, 'expected_failure', self._exc_info_to_string(err, test))

        def addUnexpectedSuccess(self, test):
            super().addUnexpectedSuccess(test)
            self.record(test, 'unexpected_success', 'unexpected success')

        def addSubTest(self, test, subtest, err):
            super().addSubTest(test, subtest, err)
            if err is not None:
                status = 'fail' if issubclass(err[0], test.failureException) else 'error'
                self.record(test, status, self._exc_info_to_string(err, subtest))

    result = unittest.TextTestRunner(verbosity=2, resultclass=Results).run(suite)
    return not result.wasSuccessful()


if __name__ == '__main__':
    raise SystemExit(main())
