"""Isolated, one-call Modal pilots. Never launch an unreserved function."""

import os
from .budget import PROFILE, reserve, finish


def run(
    job,
    group,
    worker,
    inputs,
    *,
    packages,
    gpu="L4",
    timeout=900,
    pilot=True,
    consume=None,
):
    if os.environ.get("MODAL_PROFILE") != PROFILE:
        raise ValueError("Set the project Modal profile explicitly")
    if worker.__module__ != "__main__":
        raise ValueError(
            "Run the defining worker module with python -m to serialize it by value."
        )
    import modal

    rates = {"L4": 206, "L40S": 553, "A10": 275}
    # Upper bound includes 120 s startup, 2 CPU cores, 32 GiB, 60 s shutdown
    # and a separate allowance for transfer/build costs. No autoscaled fan-out.
    forecast = (rates[gpu] + 98) * timeout
    cap = (rates[gpu] + 98) * (timeout + 180) + 250_000
    app = modal.App(
        "pharos-" + job,
        tags={"project": "pharos-atlas", "job": job},
        include_source=False,
    )
    image = modal.Image.debian_slim(python_version="3.12").pip_install(*packages)
    if group == "optics":
        image = image.apt_install("libexpat1", "libgomp1").run_commands(
            "python -c 'import rasterio, pyproj, cupy'"
        )
    task = app.function(
        image=image,
        gpu=gpu,
        serialized=True,
        cpu=(1, 2),
        memory=(8192, 32768),
        timeout=timeout,
        startup_timeout=120,
        scaledown_window=2,
        max_containers=1,
        retries=None if consume else 0,
        single_use_containers=True,
    )(worker)
    reserve(job, group, f"{gpu}, 2 CPU, 32 GiB", timeout, forecast, cap, pilot)
    status = "failed"
    try:
        with modal.enable_output(), app.run():
            print("App", app.app_id, flush=True)
            if consume is None:
                result = task.remote(inputs)
            else:
                result = 0
                for batch in task.remote_gen(inputs):
                    result += consume(batch)
            status = "success"
            return result
    finally:
        finish(job, status, app.app_id)


PACKAGES = (
    "torch==2.8.0",
    "torchvision==0.23.0",
    "transformers==4.57.6",
    "accelerate==1.12.0",
    "pillow==12.1.1",
    "sentencepiece==0.2.1",
    "protobuf==6.33.5",
    "safetensors>=0.5.0",
)
