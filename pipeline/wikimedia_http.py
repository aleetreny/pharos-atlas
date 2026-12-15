"""Separate, process-shared rate limits for Wikimedia's Action API and media hosts."""

import fcntl, json, threading, time, io
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import requests
from PIL import Image
from .sources import UA, write, sha

STATE = Path("_local/wikimedia")
STATE.mkdir(exist_ok=True, parents=True)
thread = threading.local()


@contextmanager
def lock(name):
    with (STATE / name).open("a+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
        fcntl.flock(handle, fcntl.LOCK_UN)


def session():
    if not hasattr(thread, "session"):
        thread.session = requests.Session()
        thread.session.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip"})
    thread.session.cookies.clear()
    return thread.session


def cache(path, url, data, license_id):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    tmp.replace(path)
    write(
        path.with_name(path.name + ".meta.json"),
        dict(
            path=str(path),
            url=url,
            license=license_id,
            bytes=len(data),
            fetched_utc=datetime.now(timezone.utc).isoformat(),
            sha256=sha(path),
        ),
    )


def action(path, url, license_id):
    timer = STATE / "action_at"
    with lock("api.lock"):
        if path.exists():
            meta = json.loads(path.with_name(path.name + ".meta.json").read_text())
            if meta["url"] != url or sha(path) != meta["sha256"]:
                raise ValueError(path)
            return json.loads(path.read_bytes())
        for trial in range(4):
            start = time.time()
            if timer.exists():
                time.sleep(max(0, float(timer.read_text()) - start))
            start = time.time()
            try:
                r = session().get(url, timeout=(15, 80))
                r.raise_for_status()
                result = r.json()
                if "query" in result and "error" not in result:
                    cache(path, url, r.content, license_id)
                    return result
                if result.get("error", {}).get("code") != "maxlag":
                    raise ValueError(str(result)[:180])
            except requests.RequestException as exc:
                if trial == 3:
                    raise OSError(str(exc)[:126]) from exc
                resp = exc.response
                if resp is not None and resp.status_code in (403, 429):
                    timer.write_text(
                        str(
                            time.time()
                            + max(900, int(resp.headers.get("Retry-After", "0")))
                        )
                    )
                    raise OSError("Paused by Wikimedia") from exc
            finally:
                end = time.time()
                old = float(timer.read_text()) if timer.exists() else 0
                timer.write_text(
                    str(max(old, start + 2.1, end + (5 if end - start > 1 else 0.02)))
                )
            time.sleep(5 * 2**trial)
        raise OSError("maxlag")


def media(item):
    with lock("media-request.lock"):
        timer = STATE / "media_at"
        if timer.exists():
            time.sleep(max(0, float(timer.read_text()) - time.time()))
        try:
            return _read(item)
        except requests.RequestException as ex:
            if ex.response is not None and ex.response.status_code in (429, 403):
                timer.write_text(
                    str(
                        time.time()
                        + max(900, int(ex.response.headers.get("Retry-After", "0")))
                    )
                )
            raise
        finally:
            old = float(timer.read_text()) if timer.exists() else 0
            timer.write_text(str(max(old, time.time() + 1.6)))


def _read(item):
    row, path = item
    with session().get(row.thumburl, stream=True, timeout=(10, 60)) as r:
        r.raise_for_status()
        if not r.headers.get("Content-Type", "").startswith("image/"):
            raise ValueError("Unexpected payload")
        chunks = []
        for chunk in r.iter_content(chunk_size=32768):
            chunks.append(chunk)
            if len(chunks) > 64:
                raise ValueError("Oversized thumbnail")
            time.sleep(len(chunk) / 1_250_000)
        body = b"".join(chunks)
        img = Image.open(io.BytesIO(body))
        if img.width > 500:
            raise ValueError("Expected standard size")
        img.verify()
        cache(path, row.thumburl, body, row.LicenseShortName)
    return row.sha1
