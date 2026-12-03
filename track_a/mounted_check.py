"""Check both directions of a prepared RW export using the v2 desktop client and mock model."""
import argparse
import base64
import os
from pathlib import Path
import secrets

from track_a.client import Client
from track_a.desktop import Conversation


def check(client, folder, grant):
    chat = Conversation(client, grant, folder)
    chat.connect()
    path = folder / 'mock.txt'
    reply = secrets.token_hex(16).encode()
    try:
        # Reserve the name before letting the scripted model write its fixture.
        with path.open('xb'):
            pass
        try:
            chat.send('Write the mock file')
            run = client.wait_run(chat.sid, chat.rid)
            if run['status'] != 'completed' or path.read_bytes() != b'mock-ok\n':
                raise RuntimeError('Sandbox write was not observed on the client')
            chat.poll()
            path.write_bytes(reply)
            chat.send('fixture:read-mock-file')
            rid = chat.rid
            run = client.wait_run(chat.sid, rid)
            status, events = client.events(chat.sid, 0)
            results = [e['payload']['result'] for e in events
                       if e['run_id'] == rid and e['type'] == 'tool.result'] if status == 200 else []
            if (run['status'] != 'completed' or len(results) != 1 or results[0].get('exit_code') != 0
                    or base64.b64decode(results[0].get('data', ''), validate=True) != reply):
                raise RuntimeError('Client edit was not observed by the sandbox')
        finally:
            if path.is_file() and not path.is_symlink() and path.read_bytes() in (b'', b'mock-ok\n', reply):
                path.unlink()
    finally:
        chat.close()
    print(f'PASS session={chat.sid}: mounted folder verified, both directions confirmed, session closed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--export', required=True, type=Path)
    parser.add_argument('--url', default='http://127.0.0.1:8080')
    args = parser.parse_args()
    check(Client(args.url, os.environ['PROBE_TOKEN']), args.export, os.environ['EXPORT_GRANT'])
