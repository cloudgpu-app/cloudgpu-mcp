# CloudGPU Python SDK

Rent GPUs, run bounded GPU Jobs and keep files on [CloudGPU](https://cloudgpu.app) from Python 3.9 or later. Standard library only, no runtime dependencies.

- Anything that can cost money needs `user_confirmed=True` plus a time limit and a spending limit.
- Nothing that can cost money is retried automatically. Reads are retried up to three times.
- Your API key is never printed, never put in an error and never sent to the file storage host.

## Install

The package is `cloudgpu-sdk` and the import is `cloudgpu_sdk`. **The PyPI project named `cloudgpu` belongs to somebody else and is unrelated to this SDK.**

Until `cloudgpu-sdk` is on PyPI, install the wheel from the [GitHub releases](https://github.com/cloudgpu-app/cloudgpu-mcp/releases) of this repository, or a reviewed checkout:

```bash
python -m pip install ./python
```

## Connect

```bash
cloudgpu-sdk check
cloudgpu-sdk connect --spend-limit 5
```

`check` needs no account. `connect` prints a link: sign in, review the limit and approve it in the browser. The limit is a cap, not a purchase. The key is saved in a private file that only you can read. You can also set `CLOUDGPU_API_KEY` or pass `CloudGPU(api_key=...)`.

## Run a Job

A Job starts a GPU, runs one command, stores the files you list and releases the GPU, even if your computer disconnects.

```python
from cloudgpu_sdk import CloudGPU

client = CloudGPU()
quote = client.quote(requirements={"gpu_model": "RTX 4090D"}, estimated_duration_seconds=600)
print(quote["candidates"])  # show the price to the person who pays

job = client.run_job(
    {
        "quote_id": quote["id"],
        "command": 'nvidia-smi | tee "$CLOUDGPU_OUTPUT_DIR/gpu.txt"',
        "max_minutes": 15,
        "max_spend_usd": 0.50,
        "outputs": {"files": ["gpu.txt"]},
    },
    idempotency_key="gpu-check-1",
    user_confirmed=True,  # only after that person said yes
)
job = client.wait_for_job(job["id"], on_update=lambda j: print(j["status"]))
print(client.job_logs(job["id"]))
client.download_job_outputs(job["id"], "results")
```

After a network error, call `run_job` again with the **same** idempotency key and request: it returns the first Job and never starts a second GPU. `wait_for_job` returns the current Job when its timeout passes; it does not cancel it. Use `cancel_job` for that.

`run_job_batch` submits up to 32 Jobs with one total budget. They are accepted together or not at all.

## Keep an instance

```python
config = dict(gpu_model="RTX 4090D", gpu_count=1)
terms = client.billing_quote(**config)  # hourly total, billing period and minimum charge
instance = client.rent(terms, max_minutes=120, max_spend_usd=2, user_confirmed=True, **config)
instance = client.wait_for_instance(instance["id"])
print(instance["status"], instance["ssh"]["host"], instance["ssh"]["port"])
client.destroy_instance(instance["id"], user_confirmed=True)  # erases the disk
```

The servers destroy the instance at either limit. Renting has no idempotency key: after `network_error_reconcile_before_retry`, check `list_instances()` before you rent again.

## Files

```python
saved = client.upload_file("model.safetensors", purpose="model")
client.download_file(saved["file_id"], "copy.safetensors")
```

Uploads go in parts. If one stops with `upload_paused`, continue with `upload_file(path, resume=error.resume)`. Downloads resume after a dropped connection, and the file appears only when it is complete. `storage()` shows the free allowance, the price above it and how long files are kept. Paid storage needs `accept_storage_charges=True`.

## All methods

| Area | Methods |
|---|---|
| No account needed | `readiness`, `task_fit`, `gpu_catalog`, `quote`, `get_quote` |
| Account | `connect_account`, `finish_connect`, `account`, `request_top_up`, `wait_for_funds` |
| Jobs | `run_job`, `list_jobs`, `get_job`, `wait_for_job`, `job_logs`, `job_events`, `cancel_job`, `download_job_outputs` |
| Batches | `run_job_batch`, `get_job_batch`, `cancel_job_batch` |
| Instances | `billing_quote`, `rent`, `list_instances`, `get_instance`, `wait_for_instance`, `destroy_instance` |
| Files | `storage`, `list_files`, `upload_file`, `download_file`, `delete_file` |

Calls return the JSON objects described in the [OpenAPI document](https://cloudgpu.app/openapi.json). Errors are `CloudGPUError` with `code` (stable, safe to log), `status`, `message` and `retry_after`.

`request_top_up` returns a payment link for the owner and does not pay. `wait_for_funds` is ready only after a verified top-up and enough live balance.

The command line covers `check`, `connect`, `account`, `jobs`, `job`, `logs`, `instances`, `files`, `upload` and `download`. It cannot start paid work.

## Agent frameworks

`cloudgpu_sdk.frameworks` has optional adapters for LangChain, OpenAI Agents SDK and CrewAI. Install the framework yourself. No adapter grants approval or retries paid work. The adapters were accepted with LangChain Core 1.8.0, OpenAI Agents SDK 0.24.0 and CrewAI 1.6.1, without an LLM and without paid work; other versions are not verified. To repeat that: `python -m pip install -r python/requirements-framework-acceptance.txt`, then `PYTHONPATH=python python python/integration/framework_acceptance.py`.

`cloudgpu-sdk connect --spend-limit 5 --hermes` also writes the local Hermes environment file (`HERMES_HOME`, or `~/.hermes`).

## Moving from 0.1.0

Uninstall `cloudgpu`, install `cloudgpu-sdk`, and change `from cloudgpu import ...` to `from cloudgpu_sdk import ...`. The command is now `cloudgpu-sdk`. Saved credentials and all 0.1.0 methods keep working.

## Development

```bash
PYTHONPATH=python python -m unittest discover -s python/tests
```

The tests use a local server: no network and no paid work. To publish on PyPI, the account owner adds a pending Trusted Publisher with project `cloudgpu-sdk`, owner `cloudgpu-app`, repository `cloudgpu-mcp`, workflow `publish-python.yml` and environment `pypi`. No password or token is shared.
