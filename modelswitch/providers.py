"""Providers share a single request contract. Answers never enter the model input."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import threading
import time
from contextlib import contextmanager
from pathlib import Path

import httpx
import psutil


def weights(p):
    path = (
        Path(
            os.environ.get(
                "MODELSWITCH_WEIGHTS", Path.home() / ".cache" / "modelswitch"
            )
        )
        / p.model
    )
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != p.sha256:
            raise ValueError(f"Checksum mismatch for {p.id}")
    return path


@contextmanager
def local_server(p):
    binary = os.environ.get("LLAMA_SERVER") or shutil.which("llama-server")
    if not binary:
        raise RuntimeError("Install llama-server or set LLAMA_SERVER")
    path = weights(p)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    cmd = [
        binary,
        "-m",
        str(path),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "-c",
        "4096",
        "-np",
        "1",
        "-ngl",
        "0",
        "-t",
        "4",
        "--no-webui",
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        with httpx.Client(timeout=1, trust_env=False) as ping:
            for _ in range(600):
                if proc.poll() is not None:
                    raise RuntimeError("llama-server failed to start")
                try:
                    if ping.get(url + "/health").is_success:
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(0.2)
            else:
                raise TimeoutError("Model startup timeout")
        yield url + "/v1", proc.pid
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


class HTTPModel:
    def __init__(self, p, m, client, url, pid=None):
        self.p = p
        self.m = m
        self.client = client
        self.url = url.rstrip("/")
        self.pid = pid
        self.headers = {}
        if p.key_env:
            key = os.environ.get(p.key_env)
            if not key:
                raise ValueError("Missing environment variable " + p.key_env)
            self.headers["Authorization"] = "Bearer " + key

    def __call__(self, prompt):
        messages = [
            {"role": "system", "content": self.m.system},
            {"role": "user", "content": prompt},
        ]
        body = {"model": self.p.model, "messages": messages, "stream": False}
        if self.p.provider == "ollama":
            body["options"] = {
                "temperature": 0,
                "seed": 42,
                "num_predict": self.m.max_tokens,
            }
            d = (
                self.client.post(
                    self.url + "/api/chat", headers=self.headers, json=body
                )
                .raise_for_status()
                .json()
            )
            return (
                d["message"]["content"],
                d.get("prompt_eval_count"),
                d.get("eval_count"),
            )
        body.update(temperature=0, max_tokens=self.m.max_tokens)
        if self.p.provider == "llama.cpp":
            body["seed"] = 42
            if self.m.labels:
                body["grammar"] = "root ::= " + " | ".join(
                    json.dumps(x) for x in self.m.labels
                )
        d = (
            self.client.post(
                self.url + "/chat/completions", headers=self.headers, json=body
            )
            .raise_for_status()
            .json()
        )
        u = d.get("usage") or {}
        return (
            d["choices"][0]["message"]["content"],
            u.get("prompt_tokens"),
            u.get("completion_tokens"),
        )


@contextmanager
def session(p, m):
    if p.provider == "transformers":
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer

        opts = dict(revision=p.cards[0].revision, trust_remote_code=False)
        tokenizer = AutoTokenizer.from_pretrained(p.model, **opts)
        model = AutoModelForCausalLM.from_pretrained(
            p.model, use_safetensors=True, **opts
        ).eval()

        @torch.inference_mode()
        def call(prompt):
            msgs = [
                {"role": "system", "content": m.system},
                {"role": "user", "content": prompt},
            ]
            text = tokenizer.apply_chat_template(
                msgs, tokenize=False, add_generation_prompt=True
            )
            inputs = tokenizer(text, return_tensors="pt", add_special_tokens=False)
            n = inputs.input_ids.shape[-1]
            answer = model.generate(
                **inputs, max_new_tokens=m.max_tokens, do_sample=False
            )[0, n:]
            return tokenizer.decode(answer, skip_special_tokens=True), n, len(answer)

        yield call
        return
    with httpx.Client(timeout=120, trust_env=False, follow_redirects=False) as client:
        if p.provider == "llama.cpp":
            with local_server(p) as (url, pid):
                yield HTTPModel(p, m, client, url, pid)
        else:
            yield HTTPModel(p, m, client, p.url or "http://127.0.0.1:11434")


@contextmanager
def memory_sampler(pid):
    peak = [None]
    stop = threading.Event()

    def sample():
        proc = psutil.Process(pid)
        while True:
            try:
                peak[0] = max(peak[0] or 0, proc.memory_info().rss)
            except psutil.Error:
                return
            if stop.wait(0.025):
                return

    if pid:
        thread = threading.Thread(target=sample, daemon=True)
        thread.start()
    try:
        yield peak
    finally:
        stop.set()
        if pid:
            thread.join()


def chat(root, prompt):
    """Run the active profile with the same provider settings used in evaluation."""
    from .schema import Manifest, parse

    m = Manifest.model_validate(parse((Path(root) / "modelswitch.json").read_bytes()))
    with session(m.profile(m.active), m) as generate:
        return generate(prompt)[0]
