"""Regenerate the account warehouse index from the packaged server Script.pvf."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'trainer'))
from account_vault import expand_ranges, file_digest, script_definitions


def generate(path):
    server = file_digest(path)
    rules = script_definitions(path)
    ranges = []
    for key, placement in sorted(rules.items()):
        if ranges and key == ranges[-1][1] + 1 and tuple(ranges[-1][2:]) == placement:
            ranges[-1][1] = key
        else:
            ranges.append([key, key, *placement])
    if expand_ranges(ranges) != rules or file_digest(path) != server:
        raise ValueError('Placement verification failed or source changed during extraction')
    lines = ',\n'.join('    ' + json.dumps(row) for row in ranges)
    return ('{\n  "serverSha256": "' + server + '",\n  "ranges": [\n' + lines + '\n  ]\n}\n').encode('ascii')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    if args.output.resolve() == args.archive.resolve():
        parser.error('Choose a separate output for the numeric index')
    data = generate(args.archive)
    args.output.write_bytes(data)
    print('Set INDEX_SHA256 in account_vault.py to', hashlib.sha256(data).hexdigest())
