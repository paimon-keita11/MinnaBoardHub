"""Run a required CI suite and reject missing or skipped coverage."""

import argparse
import sys
import unittest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('module', help='Python module containing the required tests')
    args = parser.parse_args()

    suite = unittest.defaultTestLoader.loadTestsFromName(args.module)
    if suite.countTestCases() == 0:
        print(f'No tests collected from {args.module}.', file=sys.stderr)
        return 1

    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if result.skipped:
        print(f'Required suite {args.module} skipped {len(result.skipped)} test(s).', file=sys.stderr)
        return 1
    return 0 if result.testsRun > 0 and result.wasSuccessful() else 1


if __name__ == '__main__':
    raise SystemExit(main())
