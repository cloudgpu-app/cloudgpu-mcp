"""Resumable file transfer. The account key is never sent to the signed storage URL."""
import hashlib
import os
import pathlib
import re
import stat
import time
import urllib.error
import urllib.request

from ._errors import CloudGPUError

CHUNK = 1024 * 1024
ATTEMPTS = 4


class _Refuse(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise CloudGPUError('redirect_refused')


class _Part:
    """One byte range of a local file, readable by http.client without loading it into memory."""

    def __init__(self, path, offset, length):
        self._file = open(path, 'rb')
        self._file.seek(offset)
        self._left = length

    def read(self, size=-1):
        if size is None or size < 0 or size > self._left:
            size = self._left
        data = self._file.read(size)
        self._left -= len(data)
        return data

    def close(self):
        self._file.close()


def sha256_of(path):
    digest = hashlib.sha256()
    with open(path, 'rb') as source:
        for block in iter(lambda: source.read(CHUNK), b''):
            digest.update(block)
    return digest.hexdigest()


def _check_url(client, url):
    # http 只给本机测试用；正式环境的签名地址必须是 https
    if not isinstance(url, str) or not (url.startswith('https://') or (client.base_url.startswith('http://') and url.startswith('http://127.0.0.1'))):
        raise CloudGPUError('insecure_transfer_url')


def _open(url, data=None, headers=None, method='GET'):
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        return urllib.request.build_opener(_Refuse()).open(request, timeout=300)
    except urllib.error.HTTPError as error:
        # 出错的响应也占着连接和临时文件，这里就关掉；HTTPError 本身仍是 OSError
        error.close()
        raise


def _signature(path):
    info = os.lstat(path)
    if not stat.S_ISREG(info.st_mode):
        raise CloudGPUError('regular_file_required')
    return info.st_size, info.st_mtime_ns


def upload(client, path, purpose, name, accept_storage_charges, resume, on_progress):
    path = pathlib.Path(path)
    before = _signature(path)
    size, digest, name = before[0], sha256_of(path), name or path.name
    if resume:
        if not re.fullmatch(r'file_[a-f0-9]{32}', resume.get('file_id', '')) or resume.get('sha256') != digest:
            raise CloudGPUError('resume_file_changed')
        plan = client._request('GET', '/v1/files/%s/upload' % resume['file_id'])
        if int(plan.get('size_bytes', -1)) != size:
            raise CloudGPUError('resume_file_changed')
    else:
        plan = client._request('POST', '/v1/files', {
            'name': name, 'purpose': purpose, 'size_bytes': size,
            'accept_storage_charges': accept_storage_charges is True})
    file_id, part_size = plan['file_id'], int(plan['part_size_bytes'])
    done = {int(part['part_number']) for part in plan.get('uploaded_parts') or []}
    offset = 0
    for number in range(1, int(plan['part_count']) + 1):
        length = min(part_size, size - offset)
        if number not in done and not _send_part(client, path, file_id, number, offset, length):
            error = CloudGPUError('upload_paused')
            # 预留 24 小时内有效；把这个字典原样传给 resume 就能接着传
            error.resume = {'file_id': file_id, 'sha256': digest}
            raise error
        offset += length
        if on_progress:
            on_progress(offset, size)
    if _signature(path) != before or sha256_of(path) != digest:
        client._request('DELETE', '/v1/files/' + file_id)
        raise CloudGPUError('file_changed_during_upload')
    return client._request('POST', '/v1/files/%s/complete' % file_id, {})


def _send_part(client, path, file_id, number, offset, length):
    for attempt in range(ATTEMPTS):
        if attempt:
            client._sleep(min(8, 2 ** attempt))
        # 每次都重新要一个签名地址：旧地址可能已经过期
        part = client._request('POST', '/v1/files/%s/parts/%d' % (file_id, number), {})
        _check_url(client, part.get('url'))
        if int(part.get('content_length', -1)) != length:
            raise CloudGPUError('invalid_upload_reservation')
        body = _Part(path, offset, length)
        try:
            with _open(part['url'], body, {'Content-Length': str(length), 'Content-Type': 'application/octet-stream'}, 'PUT'):
                return True
        except OSError:
            continue
        finally:
            body.close()
    return False


def download(client, file_id, path, sha256, overwrite, on_progress):
    if not re.fullmatch(r'file_[a-f0-9]{32}', file_id or ''):
        raise CloudGPUError('invalid_file_id')
    path = pathlib.Path(path)
    if path.is_dir():
        raise CloudGPUError('destination_is_a_directory')
    if path.exists() and not overwrite:
        raise CloudGPUError('destination_exists')
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(path.name + '.' + file_id[5:13] + '.part')
    received, expected = 0, None
    try:
        with open(partial, 'wb') as target:
            for attempt in range(ATTEMPTS):
                if attempt:
                    client._sleep(min(8, 2 ** attempt))
                transfer = client._request('POST', '/v1/files/%s/download' % file_id, {})
                _check_url(client, transfer.get('url'))
                if expected not in (None, int(transfer['size_bytes'])):
                    raise CloudGPUError('file_changed_during_download')
                expected = int(transfer['size_bytes'])
                try:
                    received = _receive(transfer['url'], target, received, expected, on_progress)
                except OSError:
                    received = target.tell()
                if received == expected:
                    break
        if received != expected:
            raise CloudGPUError('download_incomplete')
        if sha256 and sha256_of(partial) != sha256:
            raise CloudGPUError('checksum_mismatch')
        os.replace(partial, path)
    finally:
        if partial.exists():
            partial.unlink()
    return {'path': str(path), 'size_bytes': expected}


def _receive(url, target, received, expected, on_progress):
    with _open(url, headers={'Range': 'bytes=%d-' % received} if received else {}) as response:
        if received and response.headers.get('Content-Range') != 'bytes %d-%d/%d' % (received, expected - 1, expected):
            # 服务器没有按断点续传，从头来
            target.seek(0)
            target.truncate()
            received = 0
            if response.status == 206:
                return received
        while True:
            block = response.read(CHUNK)
            if not block:
                return received
            if received + len(block) > expected:
                raise CloudGPUError('unexpected_file_size')
            target.write(block)
            received += len(block)
            if on_progress:
                on_progress(received, expected)


def wait_until(client, read, finished, timeout, interval, on_update):
    """Poll `read` until `finished(value)`; returns the last value even when time runs out."""
    if not 0 <= timeout <= 86400 or not 1 <= interval <= 600:
        raise CloudGPUError('invalid_wait_limits')
    deadline, last = time.monotonic() + timeout, object()
    while True:
        value = read()
        if on_update and value.get('status') != last:
            on_update(value)
        last = value.get('status')
        remaining = deadline - time.monotonic()
        if finished(value) or remaining <= 0:
            return value
        client._sleep(min(interval, remaining))
