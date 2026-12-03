"""Operational metadata for v2 sessions. Payloads stay in the removable session state."""
import json
import os


def record(session, run, kind, payload, timestamp):
    row = dict(trace_id=session['id'], sequence=session['cursor'], timestamp=timestamp, type=kind)
    if run is None:
        return row
    row['run_id'] = run['id']
    if kind == 'run.status':
        row.update(status=payload['status'], harness=run.get('config', {}).get('harness'))
    elif kind == 'model.started':
        row['step'] = payload['step']
    elif kind == 'model.completed':
        usage = payload.get('usage') or {}
        row.update(step=payload['step'], tokens={k: usage[k] for k in
                   ('prompt_tokens', 'completion_tokens', 'total_tokens') if type(usage.get(k)) is int} or None)
    elif kind == 'tool.started':
        row.update(op_id=payload['op_id'], tool=payload['call']['tool'])
    elif kind == 'tool.result':
        result = payload['result']
        row.update(op_id=payload['op_id'], exit_code=result['exit_code'], error_kind=result['error_kind'])
    elif kind == 'run.result':
        row.update(status=payload['status'], reason=payload['reason'], cleanup_state=payload['cleanup_state'])

    # Each harness executes one model call or tool at a time. The start of a run
    # fits in the event window under the protocol's step and tool limits.
    start_kind = {'model.completed': 'model.started', 'tool.result': 'tool.started',
                  'run.result': 'run.status'}.get(kind)
    if start_kind:
        for event in reversed(session['events']):
            if event['run_id'] != run['id'] or event['type'] != start_kind:
                continue
            if kind == 'run.result' and event['payload']['status'] != 'queued':
                continue
            row['duration_ms'] = round(max(0, timestamp - event['timestamp']) * 1000, 3)
            break
    return row


class SessionTraces:
    def __init__(self, state_root):
        self.directory = state_root / 'traces' if state_root else None
        if self.directory:
            self.directory.mkdir(mode=0o700, exist_ok=True)

    def append(self, session, row):
        if self.directory is None:
            return
        path = self.directory / (session['id'] + '.jsonl')
        offset = session.get('trace_bytes', 0)
        data = (json.dumps(row, allow_nan=False) + '\n').encode()
        with path.open('a+b') as stream:
            if stream.tell() < offset:
                raise OSError('Session trace is shorter than its committed offset')
            if stream.tell() > offset:
                stream.truncate(offset)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # The next snapshot commits this offset together with the event.
        session['trace_bytes'] = offset + len(data)

    def recover(self, session):
        if self.directory is None:
            return
        path = self.directory / (session['id'] + '.jsonl')
        offset = session.get('trace_bytes', 0)
        if not offset and not path.exists():
            return
        with path.open('rb+') as stream:
            size = stream.seek(0, os.SEEK_END)
            if size < offset:
                raise OSError('Session trace is shorter than its committed offset')
            if size > offset:
                stream.truncate(offset)
