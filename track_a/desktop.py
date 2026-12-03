"""Desktop client for an existing mounted v2 export and its SSH forward."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import time
import uuid

from track_a.client import Client


class Conversation:
    def __init__(self, client, grant, export, session_id=None):
        self.export = export.resolve(strict=True)
        self.connected = False
        self.client = client
        self.grant = grant
        self.sid = session_id
        self.rid = None
        self.cursor = 0
        self.open_id = uuid.uuid4().hex
        self.pending = None
        self.closed = False

    def connect(self):
        self.connected = False
        probe = uuid.uuid4().hex
        marker = self.export / ('.agentic-verify-' + probe)
        marker.mkdir(mode=0o700)
        try:
            status, value = self.client.request('POST', '/v2/export/verify',
                                                {'grant': self.grant, 'probe': probe})
            if status != 200 or value != {'verified': True}:
                raise RuntimeError('Сервер не подтвердил выбранную папку. Проверьте экспорт и grant')
        finally:
            marker.rmdir()
        if self.sid:
            session = self.client.v2('GET', '/' + self.sid)
        else:
            session = self.client.v2('POST', '', {'grant': self.grant, 'request_id': self.open_id})
        self.sid = session['id']
        self.rid = session['active_run']
        self.closed = session['status'] == 'closed'
        self.connected = True
        return f"Сессия {self.sid} · {session['status']}"

    def send(self, text):
        if not self.connected or not self.sid or self.closed or (self.rid and not self.pending) or not text.strip():
            raise ValueError('Нужна открытая свободная сессия и текст сообщения')
        if self.pending is None:
            self.pending = {'message': text, 'request_id': uuid.uuid4().hex}
        if self.pending['message'] != text:
            raise ValueError('Сначала повторите отправку исходного сообщения с тем же ID')
        run = self.client.v2('POST', f'/{self.sid}/runs', self.pending)
        self.rid = run['id'] if run.get('result') is None else None
        self.pending = None
        return 'Вы: ' + text

    def cancel(self):
        if not self.connected or not self.rid:
            raise ValueError('Нет активного запуска')
        self.client.v2('POST', f'/{self.sid}/runs/{self.rid}/cancel', {})
        return 'Отмена запрошена'

    def close(self):
        if not self.connected or not self.sid:
            raise ValueError('Сессия не открыта')
        self.client.v2('POST', f'/{self.sid}/close', {})
        self.closed = True
        return 'Сессия закрыта'

    def poll(self):
        status, events = self.client.events(self.sid, self.cursor, timeout=3)
        if status == 410 and events.get('error') == 'cursor_expired':
            snap = events['snapshot']
            result = None
            if self.rid:
                result = self.client.v2('GET', f'/{self.sid}/runs/{self.rid}')['result']
            self.cursor, self.rid = snap['cursor'], snap['active_run']
            return 'Пропуск событий. Состояние восстановлено. ' + (json.dumps(result, ensure_ascii=False) if result else '')
        if status == 410 and events.get('error') == 'session_closed':
            self.closed = True
            return 'Сессия закрыта'
        if status != 200:
            raise RuntimeError(f'HTTP {status}')
        lines = []
        for event in events:
            self.cursor = event['sequence']
            payload = event['payload']
            if event['type'] == 'run.result':
                if self.rid == event['run_id']:
                    self.rid = None
                lines.append(payload.get('answer') or payload.get('reason') or payload['status'])
            elif event['type'] == 'tool.started':
                lines.append('Инструмент: ' + payload['call']['tool'])
            elif event['type'] == 'run.status':
                lines.append('Запуск: ' + payload['status'])
        return '\n'.join(lines)


def main():
    import tkinter as tk
    from tkinter import filedialog, ttk
    from tkinter.scrolledtext import ScrolledText

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, required=True, help='Local SSH forward port')
    parser.add_argument('--export', type=Path, help='Already enrolled local export')
    parser.add_argument('--grant', required=True, help='Grant of this export')
    parser.add_argument('--session', help='Reconnect to an existing session')
    args = parser.parse_args()
    token = os.environ.get('PROBE_TOKEN')
    if not token or not 0 < args.port < 65536:
        parser.error('Set PROBE_TOKEN and provide an existing export and valid port')
    client = Client(f'http://127.0.0.1:{args.port}', token)
    root = tk.Tk()
    if args.export is None:
        root.withdraw()
        selected = filedialog.askdirectory(parent=root, title='Выберите экспортированную папку', mustexist=True)
        if not selected:
            root.destroy()
            return
        args.export = Path(selected)
        root.deiconify()
    if not args.export.is_dir():
        parser.error('Выберите существующую папку')
    state = Conversation(client, args.grant, args.export, args.session)
    root.title('Агент · ' + str(state.export))
    frame = ttk.Frame(root, padding=12)
    frame.pack(fill='both', expand=True)
    status = tk.StringVar(value='Подключение')
    ttk.Label(frame, textvariable=status).pack(anchor='w')
    log = ScrolledText(frame, width=85, height=22, state='disabled', wrap='word')
    log.pack(fill='both', expand=True, pady=8)
    message = ttk.Entry(frame)
    message.pack(fill='x')
    bar = ttk.Frame(frame)
    bar.pack(fill='x', pady=6)
    pool = ThreadPoolExecutor(max_workers=1)
    pending = None
    polling = False

    def submit(action, *values):
        nonlocal pending
        if pending is None:
            pending = (action, pool.submit(action, *values))
            if action == state.send:
                message.state(['disabled'])
            for button in buttons:
                button.state(['disabled'])

    def append(text):
        if text:
            log.configure(state='normal')
            log.insert('end', text + '\n')
            log.see('end')
            log.configure(state='disabled')

    def refresh():
        nonlocal pending, polling, next_poll
        if pending and pending[1].done():
            action, future = pending
            pending = None
            message.state(['!disabled'])
            try:
                append(future.result())
                if action == state.connect:
                    polling = True
                if action == state.send:
                    message.delete(0, 'end')
                status.set(f"Сессия {state.sid}" if not state.closed else 'Сессия закрыта')
            except (OSError, RuntimeError, ValueError) as exc:
                polling = False
                status.set(f'{exc} · нажмите «Подключиться»')
            for button in buttons:
                button.state(['!disabled'])
        if pending is None and polling and not state.closed and time.monotonic() >= next_poll:
            next_poll = time.monotonic() + 1
            submit(state.poll)
        root.after(120, refresh)

    buttons = []
    for label, callback in [('Подключиться', lambda: submit(state.connect)),
                            ('Отправить', lambda: submit(state.send, message.get())),
                            ('Отменить запуск', lambda: submit(state.cancel)),
                            ('Закрыть сессию', lambda: submit(state.close))]:
        button = ttk.Button(bar, text=label, command=callback)
        button.pack(side='left', padx=2)
        buttons.append(button)
    next_poll = 0.0
    submit(state.connect)
    root.after(100, refresh)
    try:
        root.mainloop()
    finally:
        pool.shutdown(wait=True)


if __name__ == '__main__':
    main()
