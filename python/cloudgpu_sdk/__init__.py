"""CloudGPU client: quotes, bounded GPU Jobs, instances and persistent files.

Standard library only. Anything that can cost money needs user_confirmed=True and explicit limits,
and nothing that can cost money is ever retried automatically.
"""
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from . import _transfer
from ._errors import CloudGPUError
from ._private import private_json, private_text, read_private

__version__ = '0.2.0'
__all__ = ['CloudGPU', 'CloudGPUError', 'JOB_FINISHED', '__version__']

JOB_FINISHED = ('succeeded', 'failed', 'cancelled', 'needs_attention')
INSTANCE_SETTLED = ('running', 'stopped', 'failed')
READ_ATTEMPTS = 3
MAX_RESPONSE = 8 * 1024 * 1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise CloudGPUError('redirect_refused')


def _given(**values):
    return {name: value for name, value in values.items() if value is not None}


def _check(pattern, value, code):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise CloudGPUError(code)
    return value


def _job_id(value):
    return _check(r'job_[a-f0-9]{32}', value, 'invalid_job_id')


def _limits(max_minutes, max_spend_usd, most_minutes):
    try:
        valid = 1 <= int(max_minutes) <= most_minutes and 0 < float(max_spend_usd) <= 10000
    except (TypeError, ValueError):
        valid = False
    if not valid:
        raise CloudGPUError('spending_and_time_limits_required')


class CloudGPU:
    def __init__(self, api_key=None, base_url=None, config_dir=None):
        self.base_url = (base_url or os.environ.get('CLOUDGPU_BASE_URL') or 'https://cloudgpu.app').rstrip('/')
        if self.base_url.endswith('/v1'):
            self.base_url = self.base_url[:-3]
        u = urllib.parse.urlsplit(self.base_url)
        local = u.scheme == 'http' and u.hostname in ('127.0.0.1', 'localhost')
        if not u.hostname or u.username or u.password or u.query or u.fragment or u.path or not (u.scheme == 'https' or local):
            raise CloudGPUError('invalid_server_origin')
        self.config_dir = pathlib.Path(config_dir or os.environ.get('CLOUDGPU_CONFIG_DIR') or pathlib.Path.home() / '.config/cloudgpu')
        stored = read_private(self.config_dir / 'credentials.json') or {}
        valid = stored.get('base_url') == self.base_url and (not stored.get('expires_at') or float(stored['expires_at']) > time.time())
        self._key = api_key or os.environ.get('CLOUDGPU_API_KEY') or (stored.get('api_key') if valid else None)
        self._opener = urllib.request.build_opener(NoRedirect())
        self._sleep = time.sleep

    def __repr__(self):
        return 'CloudGPU(base_url=%r, connected=%r)' % (self.base_url, bool(self._key))

    # ---- transport ----

    def _request(self, method, path, body=None, anonymous=False, idempotency_key=None, query=None):
        if not path.startswith('/v1/') or '?' in path or '#' in path:
            raise CloudGPUError('invalid_api_path')
        headers = {'Content-Type': 'application/json', 'User-Agent': 'cloudgpu-python/' + __version__}
        if not anonymous:
            if not self._key:
                raise CloudGPUError('connect_required')
            headers['Authorization'] = 'Bearer ' + self._key
        if idempotency_key:
            headers['Idempotency-Key'] = idempotency_key
        url = self.base_url + path + ('?' + urllib.parse.urlencode(query) if query else '')
        data = None if body is None else json.dumps(body, allow_nan=False).encode()
        # 只有读取会自动重试；会花钱或改状态的请求失败后交给调用方核对
        attempts = READ_ATTEMPTS if method == 'GET' else 1
        for attempt in range(1, attempts + 1):
            try:
                return self._send(urllib.request.Request(url, data=data, headers=headers, method=method))
            except CloudGPUError as error:
                temporary = error.status in (429, 502, 503, 504) or error.code == 'network_error_reconcile_before_retry'
                if attempt == attempts or not temporary or (error.retry_after or 0) > 30:
                    raise
                self._sleep(error.retry_after or 2 ** (attempt - 1))

    def _send(self, request):
        try:
            with self._opener.open(request, timeout=30) as response:
                data = response.read(MAX_RESPONSE + 1)
        except urllib.error.HTTPError as error:
            with error:
                raise self._rejected(error) from None
        except OSError:
            raise CloudGPUError('network_error_reconcile_before_retry') from None
        if len(data) > MAX_RESPONSE:
            raise CloudGPUError('response_too_large')
        try:
            return json.loads(data)
        except ValueError:
            raise CloudGPUError('invalid_response') from None

    def _rejected(self, error):
        code, message = 'request_rejected', None
        try:
            detail = json.loads(error.read(65536)).get('error', {})
            if isinstance(detail.get('code'), str) and re.fullmatch(r'[a-z0-9_]{1,80}', detail['code']):
                code = detail['code']
            if isinstance(detail.get('message'), str):
                message = detail['message'][:500]
                if self._key:
                    message = message.replace(self._key, '[key]')
        except (ValueError, AttributeError, OSError):
            pass
        wait = error.headers.get('Retry-After', '') if error.headers else ''
        return CloudGPUError(code, error.code, message, int(wait) if wait.isdigit() else None)

    # ---- public information, no key sent ----

    def readiness(self):
        return self._request('GET', '/v1/public/agent-self-check', anonymous=True)

    def task_fit(self, **task):
        return self._request('POST', '/v1/public/task-fit', task, anonymous=True)

    def gpu_catalog(self):
        """GPU models with live prices and availability, templates and billing terms."""
        return self._request('GET', '/v1/public/gpu-catalog', anonymous=True)

    # ---- account and connection ----

    def account(self):
        return self._request('GET', '/v1/gpu/account')

    def request_top_up(self, amount_usd):
        """Returns a payment link for the owner. This does not pay."""
        return self._request('POST', '/v1/billing/top-up-link', {'amount_usd': amount_usd})

    def wait_for_funds(self, min_balance_usd, timeout=60):
        minimum = float(min_balance_usd)
        if not 0 < minimum <= 10000 or not 0 <= timeout <= 60:
            raise CloudGPUError('invalid_funding_limits')
        deadline = time.monotonic() + timeout
        while True:
            account = self.account()
            if account.get('funded') is True and float(account['balance_usd']) >= minimum:
                return {'ready': True, 'account': account}
            if time.monotonic() >= deadline:
                return {'ready': False, 'account': account}
            self._sleep(min(5, max(0, deadline - time.monotonic())))

    def connect_account(self, agent_name, spend_limit_usd, max_concurrent=1, expires_in_days=30):
        if not isinstance(agent_name, str) or not 1 <= len(agent_name) <= 64 or not 1 <= float(spend_limit_usd) <= 10000 or not 1 <= max_concurrent <= 10 or not 1 <= expires_in_days <= 90:
            raise CloudGPUError('invalid_connect_limits')
        r = self._request('POST', '/v1/agent/connect', dict(agent_name=agent_name, spend_limit_usd=spend_limit_usd, max_concurrent=max_concurrent, expires_in_days=expires_in_days), anonymous=True)
        _check(r'[a-f0-9]{64}', r.get('device_code', ''), 'invalid_device_response')
        private_json(self.config_dir / 'pending-connect.json', dict(device_code=r['device_code'], base_url=self.base_url, until=time.time() * 1000 + min(1800, float(r['expires_in'])) * 1000, interval=max(5, float(r.get('interval', 5)))))
        return {k: r[k] for k in ['google_link', 'verification_uri_complete', 'user_code', 'expires_in'] if k in r}

    def finish_connect(self, timeout=60):
        if not 0 <= timeout <= 60:
            raise CloudGPUError('invalid_connect_timeout')
        pending = read_private(self.config_dir / 'pending-connect.json') or {}
        if pending.get('base_url') != self.base_url or not time.time() * 1000 < pending.get('until', 0) <= time.time() * 1000 + 1801000:
            raise CloudGPUError('no_pending_connect')
        deadline = min(time.monotonic() + timeout, time.monotonic() + pending['until'] / 1000 - time.time())
        while True:
            try:
                cred = self._request('POST', '/v1/agent/connect/token', {'device_code': pending['device_code']}, anonymous=True)
                if not isinstance(cred.get('api_key'), str) or not cred['api_key']:
                    raise CloudGPUError('invalid_credential_response')
                private_json(self.config_dir / 'credentials.json', {**cred, 'base_url': self.base_url})
                self._key = cred['api_key']
                (self.config_dir / 'pending-connect.json').unlink()
                return {'connected': True, **{k: cred[k] for k in ['key_id', 'agent_name', 'spend_limit_usd', 'max_concurrent', 'expires_at'] if k in cred}}
            except CloudGPUError as e:
                if e.code not in ('authorization_pending', 'slow_down'):
                    raise
                if time.monotonic() >= deadline:
                    return {'connected': False, 'pending': True}
                self._sleep(min(max(5, pending['interval']), max(0, deadline - time.monotonic())))

    # ---- quotes ----

    def quote(self, **requirements):
        return self._request('POST', '/v1/quotes', requirements, anonymous=not self._key)

    def get_quote(self, quote_id):
        return self._request('GET', '/v1/quotes/' + _check(r'[A-Za-z0-9_-]{1,80}', quote_id, 'invalid_quote_id'), anonymous=not self._key)

    def billing_quote(self, gpu_model, gpu_count=1, template=None, disk_gb=None, continent=None):
        """Exact hourly total, billing period and minimum charge for one configuration, for the owner to accept."""
        return self._request('POST', '/v1/gpu/billing-quote', _given(gpuModel=gpu_model, gpuCount=gpu_count, templateId=template, diskGb=disk_gb, continent=continent))

    # ---- Jobs: start a GPU, run one command, release the GPU ----

    def run_job(self, request, idempotency_key, user_confirmed=False):
        """Submit one approved Job. After a network error, repeat with the same key: it never starts a second GPU."""
        self._approved(idempotency_key, user_confirmed)
        self._bounded_job(request)
        return self._request('POST', '/v1/jobs', request, idempotency_key=idempotency_key)

    @staticmethod
    def _approved(idempotency_key, user_confirmed):
        if user_confirmed is not True or not isinstance(idempotency_key, str) or not re.fullmatch(r'[A-Za-z0-9._:-]{1,128}', idempotency_key):
            raise CloudGPUError('explicit_approval_and_idempotency_required')

    @staticmethod
    def _bounded_job(request):
        if not isinstance(request.get('quote_id'), str) or not request['quote_id']:
            raise CloudGPUError('quote_and_bounds_required')
        try:
            _limits(request.get('max_minutes'), request.get('max_spend_usd'), 1440)
        except CloudGPUError:
            raise CloudGPUError('quote_and_bounds_required') from None

    def list_jobs(self, limit=20):
        if not 1 <= limit <= 100:
            raise CloudGPUError('invalid_limit')
        return self._request('GET', '/v1/jobs', query={'limit': limit})['data']

    def get_job(self, job_id):
        return self._request('GET', '/v1/jobs/' + _job_id(job_id))

    def job_logs(self, job_id):
        """The last part of the command's output."""
        return self._request('GET', '/v1/jobs/%s/logs' % _job_id(job_id))['tail']

    def job_events(self, job_id):
        return self._request('GET', '/v1/jobs/%s/events' % _job_id(job_id))['data']

    def cancel_job(self, job_id):
        """Stop the Job and release its GPU. Results that were not collected are lost."""
        return self._request('POST', '/v1/jobs/%s/cancel' % _job_id(job_id), {})

    def wait_for_job(self, job_id, timeout=3600, interval=15, on_update=None):
        """Poll until the Job ends or `timeout` seconds pass; check `status`. Timing out does not cancel it."""
        _job_id(job_id)
        return _transfer.wait_until(self, lambda: self.get_job(job_id), lambda job: job.get('status') in JOB_FINISHED, timeout, interval, on_update)

    def download_job_outputs(self, job_id, directory):
        """Download every collected output file and check its SHA-256. Existing files are never replaced."""
        collection = self.get_job(job_id).get('output_collection') or {}
        if collection.get('status') not in ('succeeded', 'failed'):
            raise CloudGPUError('outputs_not_ready')
        root, saved = pathlib.Path(directory).resolve(), []
        for item in collection.get('files') or []:
            if item.get('status') != 'ready':
                continue
            target = (root / item['path']).resolve()
            if root not in target.parents:
                raise CloudGPUError('unsafe_output_path')
            saved.append(self.download_file(item['file_id'], target, sha256=item['sha256']))
        return saved

    # ---- batches: up to 32 Jobs accepted together or not at all ----

    def run_job_batch(self, jobs, total_budget_usd, idempotency_key, user_confirmed=False):
        self._approved(idempotency_key, user_confirmed)
        jobs = list(jobs)
        if not 1 <= len(jobs) <= 32:
            raise CloudGPUError('invalid_batch')
        for job in jobs:
            self._bounded_job(job)
        if sum(float(job['max_spend_usd']) for job in jobs) > float(total_budget_usd) + 1e-9:
            raise CloudGPUError('batch_budget_exceeded')
        return self._request('POST', '/v1/job-batches', {'jobs': jobs, 'total_budget_usd': total_budget_usd}, idempotency_key=idempotency_key)

    def get_job_batch(self, batch_id):
        return self._request('GET', '/v1/job-batches/' + _check(r'[a-f0-9]{32}', batch_id, 'invalid_batch_id'))

    def cancel_job_batch(self, batch_id):
        return self._request('POST', '/v1/job-batches/%s/cancel' % _check(r'[a-f0-9]{32}', batch_id, 'invalid_batch_id'), {})

    # ---- instances: a GPU you keep until you destroy it ----

    def list_instances(self):
        return self._request('GET', '/v1/gpu/instances')['data']

    def get_instance(self, instance_id):
        return self._request('GET', '/v1/gpu/instances/' + _check(r'[A-Za-z0-9_-]{1,80}', instance_id, 'invalid_instance_id'))

    def rent(self, billing_quote, max_minutes, max_spend_usd, user_confirmed=False, idle_minutes=None, setup_script=None, **configuration):
        """Rent the configuration of an accepted `billing_quote`; pass the same gpu_model, gpu_count, template,
        disk_gb and continent. The servers destroy the GPU at either limit.

        This request has no idempotency key. After `network_error_reconcile_before_retry`, call
        `list_instances` before renting again.
        """
        if user_confirmed is not True:
            raise CloudGPUError('explicit_approval_required')
        _limits(max_minutes, max_spend_usd, 10080)
        quote_id = billing_quote.get('billingQuoteId') if isinstance(billing_quote, dict) else None
        if not isinstance(quote_id, str) or not quote_id:
            raise CloudGPUError('billing_quote_required')
        unknown = set(configuration) - {'gpu_model', 'gpu_count', 'template', 'disk_gb', 'continent'}
        if unknown:
            raise TypeError('unknown rental option: ' + ', '.join(sorted(unknown)))
        return self._request('POST', '/v1/gpu/instances', _given(
            billing_quote_id=quote_id, billing_accepted=True, max_minutes=max_minutes, max_spend_usd=max_spend_usd,
            idle_minutes=idle_minutes, setup_script=setup_script, **configuration))

    def wait_for_instance(self, instance_id, timeout=1200, interval=10, on_update=None):
        """Poll until the instance is running, stopped or failed, or `timeout` seconds pass; check `status`."""
        return _transfer.wait_until(self, lambda: self.get_instance(instance_id), lambda i: i.get('status') in INSTANCE_SETTLED, timeout, interval, on_update)

    def destroy_instance(self, instance_id, user_confirmed=False):
        """Stop billing and erase the disk. Copy your results first."""
        if user_confirmed is not True:
            raise CloudGPUError('explicit_approval_required')
        return self._request('POST', '/v1/gpu/instances/%s/destroy' % _check(r'[A-Za-z0-9_-]{1,80}', instance_id, 'invalid_instance_id'), {})

    # ---- persistent files ----

    def storage(self):
        """Used bytes, free allowance, overage price and retention."""
        return self._request('GET', '/v1/storage')

    def list_files(self):
        return self._request('GET', '/v1/files')['data']

    def upload_file(self, path, purpose='artifact', name=None, accept_storage_charges=False, resume=None, on_progress=None):
        """Upload one regular file in parts. On `upload_paused`, call again with `resume=error.resume`."""
        if purpose not in ('artifact', 'workspace', 'model', 'dataset'):
            raise CloudGPUError('invalid_file_purpose')
        return _transfer.upload(self, path, purpose, name, accept_storage_charges, resume, on_progress)

    def download_file(self, file_id, path, sha256=None, overwrite=False, on_progress=None):
        """Download to `path`, resuming after interruptions. The file appears only when it is complete."""
        return _transfer.download(self, file_id, path, sha256, overwrite, on_progress)

    def delete_file(self, file_id):
        return self._request('DELETE', '/v1/files/' + _check(r'file_[a-f0-9]{32}', file_id, 'invalid_file_id'))
