"""Jobs, instances and files against a local fake server; no network and no paid work."""
import contextlib
import hashlib
import http.server
import io
import json
import pathlib
import re
import tempfile
import threading
import unittest

from cloudgpu_sdk import CloudGPU, CloudGPUError, _transfer
from cloudgpu_sdk.__main__ import main

JOB = 'job_' + 'a' * 32
FILE = 'file_' + 'b' * 32
DATA = bytes(range(256)) * 40  # 10240 bytes, three parts of 4096
KEY = 'fixture-key'


class Api(http.server.BaseHTTPRequestHandler):
    calls, state = [], {}

    def log_message(self, *args):
        pass

    def reply(self, value, status=200, headers=()):
        data = value if isinstance(value, bytes) else json.dumps(value).encode()
        self.send_response(status)
        self.send_header('Content-Length', str(len(data)))
        for name, text in headers:
            self.send_header(name, text)
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        body = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        s, base = self.state, 'http://127.0.0.1:%d' % self.server.server_port
        self.calls.append((self.command, self.path, dict(self.headers), body))
        failures = s.get('fail', {}).get((self.command, self.path.split('?')[0]))
        if failures:
            status, headers = failures.pop(0)
            return self.reply({'error': {'code': 'busy_now', 'message': 'wait, ' + KEY}}, status, headers)
        if self.path.startswith('/signed/'):
            return self.signed(body)
        if self.path == '/v1/jobs/' + JOB:
            return self.reply({'id': JOB, 'status': s['statuses'].pop(0) if len(s['statuses']) > 1 else s['statuses'][0], 'output_collection': s.get('outputs')})
        if self.path == '/v1/jobs/%s/logs' % JOB:
            return self.reply({'tail': 'line 1\nline 2'})
        if self.path.startswith('/v1/jobs?'):
            return self.reply({'data': [{'id': JOB}]})
        if self.path == '/v1/gpu/instances' and self.command == 'GET':
            return self.reply({'data': [{'id': '1', 'ssh': {'host': 'h', 'password': 'fixture-password'}}]})
        if self.path == '/v1/files' and self.command == 'POST':
            return self.reply({'file_id': FILE, 'part_size_bytes': 4096, 'part_count': 3})
        if self.path == '/v1/files/%s/upload' % FILE:
            return self.reply({'file_id': FILE, 'size_bytes': len(DATA), 'part_size_bytes': 4096, 'part_count': 3, 'uploaded_parts': [{'part_number': n} for n in s['parts']]})
        part = re.fullmatch('/v1/files/%s/parts/([0-9]+)' % FILE, self.path)
        if part:
            number = int(part.group(1))
            return self.reply({'url': s.get('url') or base + '/signed/%d' % number, 'content_length': min(4096, len(DATA) - 4096 * (number - 1))})
        if self.path == '/v1/files/%s/download' % FILE:
            return self.reply({'url': base + '/signed/get', 'size_bytes': len(DATA)})
        self.reply({'id': 'ok', 'file_id': FILE, 'status': 'ready'})

    def signed(self, body):
        s = self.state
        if self.command == 'PUT':
            if s['broken_parts'] > 0:
                s['broken_parts'] -= 1
                return self.reply(b'', 500)
            s['parts'][int(self.path.rsplit('/', 1)[1])] = body
            return self.reply(b'')
        asked = re.fullmatch('bytes=([0-9]+)-', self.headers.get('Range') or '')
        start = int(asked.group(1)) if asked and not s.get('no_range') else 0
        if s['cut']:
            # 声明完整长度但只发一半，模拟断线
            self.send_response(206 if start else 200)
            self.send_header('Content-Length', str(len(DATA) - start))
            if start:
                self.send_header('Content-Range', 'bytes %d-%d/%d' % (start, len(DATA) - 1, len(DATA)))
            self.end_headers()
            self.wfile.write(DATA[start:start + s['cut'].pop(0)])
            self.close_connection = True
            return None
        headers = [('Content-Range', 'bytes %d-%d/%d' % (start, len(DATA) - 1, len(DATA)))] if start else []
        return self.reply(DATA[start:], 206 if start else 200, headers)

    do_GET = do_POST = do_PUT = do_DELETE = handle_any


class ComputeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Api)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = 'http://127.0.0.1:%d' % cls.server.server_port

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = pathlib.Path(folder.name)
        Api.calls = []
        Api.state = {'statuses': ['succeeded'], 'parts': {}, 'broken_parts': 0, 'cut': []}
        self.client = CloudGPU(api_key=KEY, base_url=self.base, config_dir=self.dir / 'config')
        self.slept = []
        self.client._sleep = self.slept.append
        self.source = self.dir / 'model.bin'
        self.source.write_bytes(DATA)

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(CloudGPUError) as raised:
            call(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)
        return raised.exception

    def paths(self, method=None):
        return [c[1] for c in Api.calls if method in (None, c[0])]

    # ---- transport ----

    def test_reads_retry_and_honour_retry_after(self):
        Api.state['fail'] = {('GET', '/v1/jobs/' + JOB): [(429, [('Retry-After', '7')]), (503, [])]}
        self.assertEqual(self.client.get_job(JOB)['status'], 'succeeded')
        self.assertEqual(self.slept, [7, 2])

    def test_a_long_retry_after_is_returned_to_the_caller(self):
        Api.state['fail'] = {('GET', '/v1/jobs/' + JOB): [(429, [('Retry-After', '600')])]}
        self.assertEqual(self.refused('busy_now', self.client.get_job, JOB).retry_after, 600)
        self.assertEqual(len(Api.calls), 1)

    def test_paid_and_destructive_requests_are_never_retried(self):
        request = {'quote_id': 'q', 'command': 'true', 'max_minutes': 5, 'max_spend_usd': 1}
        quote = {'billingQuoteId': 'b'}
        for path, call in [
            ('/v1/jobs', lambda: self.client.run_job(request, 'k', True)),
            ('/v1/job-batches', lambda: self.client.run_job_batch([request], 1, 'k', True)),
            ('/v1/gpu/instances', lambda: self.client.rent(quote, 60, 1, True, gpu_model='X')),
            ('/v1/gpu/instances/9/destroy', lambda: self.client.destroy_instance('9', True)),
        ]:
            Api.calls = []
            Api.state['fail'] = {('POST', path): [(503, []), (503, [])]}
            self.refused('busy_now', call)
            self.assertEqual(self.paths(), [path])

    def test_error_message_is_available_but_never_contains_the_key(self):
        Api.state['fail'] = {('POST', '/v1/jobs/%s/cancel' % JOB): [(409, [])]}
        error = self.refused('busy_now', self.client.cancel_job, JOB)
        self.assertEqual((str(error), error.message, error.status), ('busy_now', 'wait, [key]', 409))
        self.assertNotIn(KEY, repr(self.client))

    # ---- Jobs ----

    def test_wait_for_job_reports_changes_and_stops_at_the_end(self):
        Api.state['statuses'] = ['queued', 'running', 'running', 'failed']
        seen = []
        job = self.client.wait_for_job(JOB, timeout=600, interval=15, on_update=lambda j: seen.append(j['status']))
        self.assertEqual((job['status'], seen, len(self.slept)), ('failed', ['queued', 'running', 'failed'], 3))

    def test_wait_timeout_returns_the_running_job_without_cancelling(self):
        Api.state['statuses'] = ['running']
        self.assertEqual(self.client.wait_for_job(JOB, timeout=0)['status'], 'running')
        self.assertEqual(self.paths('POST'), [])

    def test_logs_and_list(self):
        self.assertEqual(self.client.job_logs(JOB), 'line 1\nline 2')
        self.assertEqual(self.client.list_jobs(limit=5)[0]['id'], JOB)
        self.assertEqual(self.paths()[-1], '/v1/jobs?limit=5')

    def test_batch_needs_approval_bounds_and_enough_total_budget(self):
        job = {'quote_id': 'q', 'command': 'true', 'max_minutes': 5, 'max_spend_usd': 1}
        self.refused('explicit_approval_and_idempotency_required', self.client.run_job_batch, [job], 1, 'k')
        self.refused('batch_budget_exceeded', self.client.run_job_batch, [job, job], 1.5, 'k', True)
        self.refused('quote_and_bounds_required', self.client.run_job_batch, [{'command': 'true'}], 1, 'k', True)
        self.refused('invalid_batch', self.client.run_job_batch, [job] * 33, 99, 'k', True)
        self.assertEqual(Api.calls, [])

    def test_ids_cannot_change_the_request_path(self):
        self.refused('invalid_job_id', self.client.get_job, '../files')
        self.refused('invalid_instance_id', self.client.get_instance, '1/../../x')
        self.refused('invalid_file_id', self.client.delete_file, 'file_1')
        self.refused('invalid_quote_id', self.client.get_quote, 'a?b')
        self.assertEqual(Api.calls, [])

    # ---- instances ----

    def test_rent_needs_an_accepted_quote_limits_and_approval(self):
        quote = {'billingQuoteId': 'bill-1'}
        self.refused('explicit_approval_required', self.client.rent, quote, 60, 1, gpu_model='X')
        self.refused('spending_and_time_limits_required', self.client.rent, quote, None, 1, True, gpu_model='X')
        self.refused('spending_and_time_limits_required', self.client.rent, quote, 60, 0, True, gpu_model='X')
        self.refused('billing_quote_required', self.client.rent, {}, 60, 1, True, gpu_model='X')
        self.refused('explicit_approval_required', self.client.destroy_instance, '9')
        with self.assertRaises(TypeError):
            self.client.rent(quote, 60, 1, True, gpu='X')
        self.assertEqual(Api.calls, [])
        self.client.rent(quote, 60, 1, True, gpu_model='X', gpu_count=2)
        self.assertEqual(json.loads(Api.calls[0][3]), {'billing_quote_id': 'bill-1', 'billing_accepted': True, 'max_minutes': 60, 'max_spend_usd': 1, 'gpu_model': 'X', 'gpu_count': 2})

    # ---- files ----

    def test_upload_sends_every_part_and_keeps_the_key_away_from_storage(self):
        Api.state['broken_parts'] = 2
        done = []
        self.client.upload_file(self.source, 'model', on_progress=lambda n, total: done.append((n, total)))
        self.assertEqual(b''.join(Api.state['parts'][n] for n in (1, 2, 3)), DATA)
        self.assertEqual(done, [(4096, 10240), (8192, 10240), (10240, 10240)])
        self.assertFalse(any('Authorization' in c[2] for c in Api.calls if c[1].startswith('/signed/')))
        self.assertIs(json.loads(Api.calls[0][3])['accept_storage_charges'], False)

    def test_paused_upload_resumes_without_a_second_reservation(self):
        Api.state['broken_parts'] = _transfer.ATTEMPTS
        paused = self.refused('upload_paused', self.client.upload_file, self.source)
        self.assertEqual(paused.resume, {'file_id': FILE, 'sha256': hashlib.sha256(DATA).hexdigest()})
        Api.state['parts'] = {1: DATA[:4096]}
        Api.calls = []
        self.client.upload_file(self.source, resume=paused.resume)
        self.assertNotIn('/v1/files', self.paths())
        self.assertNotIn('/signed/1', self.paths())
        self.assertEqual(b''.join(Api.state['parts'][n] for n in (1, 2, 3)), DATA)
        self.source.write_bytes(DATA[::-1])
        self.refused('resume_file_changed', self.client.upload_file, self.source, resume=paused.resume)

    def test_upload_refuses_links_and_plain_http_storage(self):
        link = self.dir / 'link'
        link.symlink_to(self.source)
        self.refused('regular_file_required', self.client.upload_file, link)
        Api.state['url'] = 'http://storage.example/part'
        self.refused('insecure_transfer_url', self.client.upload_file, self.source)

    def test_download_resumes_after_a_cut_connection(self):
        Api.state['cut'] = [3000, 2000]
        target = self.dir / 'out/model.bin'
        self.assertEqual(self.client.download_file(FILE, target, sha256=hashlib.sha256(DATA).hexdigest())['size_bytes'], len(DATA))
        self.assertEqual(target.read_bytes(), DATA)
        ranges = [c[2].get('Range') for c in Api.calls if c[1] == '/signed/get']
        self.assertEqual(ranges, [None, 'bytes=3000-', 'bytes=5000-'])
        self.assertEqual([p.name for p in target.parent.iterdir()], ['model.bin'])

    def test_download_starts_again_when_ranges_are_ignored(self):
        Api.state.update(cut=[3000], no_range=True)
        self.client.download_file(FILE, self.dir / 'copy')
        self.assertEqual((self.dir / 'copy').read_bytes(), DATA)

    def test_failed_download_leaves_nothing_and_replaces_nothing(self):
        self.refused('checksum_mismatch', self.client.download_file, FILE, self.dir / 'copy', sha256='0' * 64)
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), ['model.bin'])
        self.refused('destination_exists', self.client.download_file, FILE, self.source)
        Api.state['cut'] = [10] * _transfer.ATTEMPTS
        self.refused('download_incomplete', self.client.download_file, FILE, self.dir / 'copy')
        self.assertEqual(self.source.read_bytes(), DATA)

    def test_job_outputs_are_checked_and_stay_inside_the_folder(self):
        item = {'path': 'result/model.bin', 'file_id': FILE, 'sha256': hashlib.sha256(DATA).hexdigest(), 'status': 'ready'}
        Api.state['outputs'] = {'status': 'succeeded', 'files': [item, dict(item, path='gone', status='deleted')]}
        saved = self.client.download_job_outputs(JOB, self.dir / 'out')
        self.assertEqual([s['size_bytes'] for s in saved], [len(DATA)])
        self.assertEqual((self.dir / 'out/result/model.bin').read_bytes(), DATA)
        Api.state['outputs'] = {'status': 'succeeded', 'files': [dict(item, path='../escape')]}
        self.refused('unsafe_output_path', self.client.download_job_outputs, JOB, self.dir / 'out')
        Api.state['outputs'] = {'status': 'collecting'}
        self.refused('outputs_not_ready', self.client.download_job_outputs, JOB, self.dir / 'out')

    # ---- command line ----

    def test_command_line_hides_ssh_passwords_and_reports_errors(self):
        from unittest.mock import patch
        environment = {'CLOUDGPU_API_KEY': KEY, 'CLOUDGPU_BASE_URL': self.base, 'CLOUDGPU_CONFIG_DIR': str(self.dir / 'config')}
        out, err = io.StringIO(), io.StringIO()
        with patch.dict('os.environ', environment), contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            main(['instances'])
            main(['logs', JOB])
            with self.assertRaises(SystemExit) as stopped:
                main(['job', 'wrong'])
        self.assertIn('line 2', out.getvalue())
        self.assertNotIn('fixture-password', out.getvalue())
        self.assertEqual((stopped.exception.code, err.getvalue()), (1, 'CloudGPU: invalid_job_id\n'))


if __name__ == '__main__':
    unittest.main()
