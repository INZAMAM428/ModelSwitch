"""Optional single-project queue for Docker deployments."""

import os

from celery import Celery

from .jobs import execute

app = Celery("modelswitch", broker=os.environ["MODELSWITCH_BROKER"])
app.conf.update(
    task_ignore_result=True, accept_content=["json"], worker_prefetch_multiplier=1
)


@app.task(name="modelswitch.evaluate")
def evaluate(key):
    execute(os.environ["MODELSWITCH_ROOT"], key)
