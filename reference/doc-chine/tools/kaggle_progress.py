#!/usr/bin/env python3
"""Suivi standardisé d'un notebook Kaggle (images ou audio).

Lit le flux de logs SSE de Kaggle (avec timestamps) et calcule :
  - éléments faits / total, pourcentage ;
  - temps moyen par élément ;
  - éléments restants ;
  - ETA à partir du débit récent (audio) ou du temps total du batch (images) ;
  - durée audio déjà générée (mode audio) ;
  - statut du kernel.

Exemples :
  python3 tools/kaggle_progress.py images owner/mon-kernel-krea
  python3 tools/kaggle_progress.py audio owner/mon-kernel-tts --follow
  python3 tools/kaggle_progress.py auto owner/mon-kernel --json
  python3 tools/kaggle_progress.py images owner/mon-kernel --follow \
      --download /tmp/img --file-pattern '^img/.*\\.png$'

Le token est lu dans KAGGLE_API_TOKEN, sinon dans ~/.kaggle/pat, sinon
~/.kaggle/access_token (comme le CLI Kaggle). Aucun secret n'est écrit.
"""
import argparse
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    from kaggle.api.kaggle_api_extended import KaggleApi
except ImportError:
    sys.exit("Le package kaggle est requis : pip install kaggle")

IMG_RE = re.compile(
    r"IMG\s+(\d+)\s*/\s*(\d+)\s+(\S+)\s+(\d+)x(\d+)\s+([\d.]+)s"
    r"(?:\s+total=([\d.]+)s)?"
)
AUD_RE = re.compile(
    r"\[(\d+)\s*/\s*(\d+)\]\s+(\S+)\s+([\d.]+)s\s+\(([\d.]+)\s*c/s\)"
)
AUD_DONE_RE = re.compile(r"DONE\s+(\d+)\s+of\s+(\d+)\s+in\s+([\d.]+)\s*s")
BATCH_DONE_RE = re.compile(r"BATCH DONE\s+(\d+)\s+of\s+(\d+)")


def parse_ref(ref: str) -> str:
    ref = ref.strip().rstrip("/")
    for prefix in ("https://www.kaggle.com/code/", "http://www.kaggle.com/code/",
                   "https://www.kaggle.com/", "www.kaggle.com/code/"):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
            break
    parts = [p for p in ref.split("/") if p]
    if len(parts) < 2:
        raise SystemExit("référence attendue : owner/kernel-slug")
    return "/".join(parts[:3])


def auth():
    if not os.environ.get("KAGGLE_API_TOKEN"):
        for p in (Path.home() / ".kaggle" / "pat", Path.home() / ".kaggle" / "access_token"):
            if p.exists():
                os.environ["KAGGLE_API_TOKEN"] = p.read_text(encoding="utf-8").strip()
                break
    api = KaggleApi()
    api.authenticate()
    return api


def status_of(api, ref: str) -> str:
    try:
        raw = api.kernels_status(ref)
    except Exception as e:
        return f"status? ({str(e)[:60]})"
    if isinstance(raw, dict):
        s = raw.get("status") or raw.get("kernelWorkerStatus") or ""
    elif hasattr(raw, "status"):
        s = raw.status
    else:
        s = str(raw)
        try:
            d = json.loads(s)
            if isinstance(d, dict):
                s = d.get("status") or d.get("kernelWorkerStatus") or s
        except Exception:
            pass
    s = str(s).split(".")[-1].strip().strip('"')
    return s or "UNKNOWN"


class State:
    def __init__(self, kind: str):
        self.kind = kind
        self.detected = None
        self.done = 0
        self.total = 0
        self.last = ""
        self.last_dur = 0.0
        self.elapsed = None          # secondes depuis le début du kernel (events)
        self.batch_elapsed = None    # total= du batch images
        self.status = "RUNNING"
        self.finished = False
        self.recent = []             # (temps_event, index) pour le débit audio
        self.audio_sum = 0.0
        self.seen = set()
        self.errors = 0

    # ------------------------------------------------------------------ feed
    def feed(self, ev):
        data = ev.get("data") or ""
        t = ev.get("time")
        try:
            t = float(t) if t is not None else None
        except (TypeError, ValueError):
            t = None
        for line in data.replace("\r", "\n").splitlines():
            line = line.strip()
            if not line:
                continue
            m = IMG_RE.search(line)
            if m:
                self.detected = "images"
                self.done = int(m.group(1))
                self.total = int(m.group(2))
                self.last = m.group(3)
                self.last_dur = float(m.group(6))
                if m.group(7):
                    self.batch_elapsed = float(m.group(7))
                if t is not None:
                    self.elapsed = t
                continue
            m = AUD_RE.search(line)
            if m:
                self.detected = "audio"
                i, n = int(m.group(1)), int(m.group(2))
                self.done, self.total = i, n
                self.last = m.group(3)
                self.last_dur = float(m.group(4))
                if m.group(3) not in self.seen:
                    self.seen.add(m.group(3))
                    self.audio_sum += self.last_dur
                if t is not None:
                    self.elapsed = t
                    self.recent.append((t, i))
                    self.recent = self.recent[-30:]
                continue
            m = BATCH_DONE_RE.search(line)
            if m:
                self.finished = True
                self.status = "COMPLETE"
                continue
            m = AUD_DONE_RE.search(line)
            if m:
                self.finished = True
                self.status = "COMPLETE"
                if self.elapsed is None:
                    self.elapsed = float(m.group(3))
                continue
            if "Traceback" in line or line.startswith("Error"):
                self.errors += 1

    # ------------------------------------------------------------------ metrics
    def metrics(self):
        d, n = self.done, self.total
        pct = (100.0 * d / n) if n else 0.0
        remaining = max(0, n - d)
        avg = eta = None
        if self.detected == "images" or (self.kind == "images" and d):
            elapsed = self.batch_elapsed if self.batch_elapsed is not None else self.elapsed
            if elapsed and d:
                avg = elapsed / d
                eta = remaining * avg
        elif d:
            # audio : privilégier le débit récent (hors setup)
            if len(self.recent) >= 2:
                (t0, i0), (t1, i1) = self.recent[0], self.recent[-1]
                if i1 > i0 and t1 > t0:
                    avg = (t1 - t0) / (i1 - i0)
                    eta = (n - i1) * avg
            if avg is None and self.elapsed and d:
                avg = self.elapsed / d
                eta = remaining * avg
        return d, n, pct, remaining, avg, eta

    def line(self):
        d, n, pct, remaining, avg, eta = self.metrics()
        parts = []
        name = "Images" if (self.detected == "images" or self.kind == "images") else "Audio"
        if n:
            parts.append(f"{name} {d}/{n} {pct:.1f}%")
        else:
            parts.append(f"{name} 0/?")
        if avg is not None:
            unit = "s/img" if self.detected == "images" or self.kind == "images" else "s/ligne"
            parts.append(f"{avg:.1f} {unit}")
        if n:
            parts.append(f"reste {remaining}")
        if eta is not None:
            parts.append(f"ETA {eta/60:.1f} min")
        if self.detected == "audio" or self.kind == "audio":
            if self.audio_sum:
                parts.append(f"audio {self.audio_sum:.0f}s")
            if self.last_dur:
                parts.append(f"dernière {self.last_dur:.2f}s")
        if self.elapsed is not None:
            parts.append(f"écoulé {self.elapsed/60:.1f} min")
        parts.append(self.status)
        if self.errors:
            parts.append(f"erreurs {self.errors}")
        return " | ".join(parts)

    def as_json(self):
        d, n, pct, remaining, avg, eta = self.metrics()
        return {
            "kind": self.detected or self.kind,
            "done": d, "total": n, "pct": round(pct, 1),
            "remaining": remaining,
            "avg_sec": round(avg, 2) if avg is not None else None,
            "eta_sec": round(eta, 1) if eta is not None else None,
            "elapsed_sec": round(self.elapsed, 1) if self.elapsed is not None else None,
            "batch_elapsed_sec": self.batch_elapsed,
            "audio_sec": round(self.audio_sum, 1),
            "last_dur_sec": round(self.last_dur, 2),
            "status": self.status,
            "last": self.last,
        }


def follow(api, ref, state, kind, interval, once_seconds=None, download=None, pattern=None,
           quiet=False, retries=8, retry_delay=5.0):
    q = queue.Queue()

    def reader():
        attempt = 0
        while True:
            try:
                for ev in api.kernels_logs_stream(ref):
                    q.put(ev)
                q.put(("__end__",))
                return
            except Exception as e:  # noqa: BLE001
                attempt += 1
                q.put(("__err__", str(e), attempt))
                if attempt > retries:
                    q.put(None)
                    return
                time.sleep(retry_delay)

    th = threading.Thread(target=reader, daemon=True)
    th.start()
    start = time.time()
    last_print = time.time()
    stream_done = False
    while True:
        try:
            ev = q.get(timeout=0.5)
        except queue.Empty:
            ev = "timeout"
        if isinstance(ev, tuple):
            if ev[0] == "__end__":
                stream_done = True
                break
            if ev[0] == "__err__":
                if not quiet:
                    print(f"stream interrompu ({ev[2]}/{retries}), reconnexion dans {retry_delay:.0f}s...",
                          file=sys.stderr)
                if ev[2] > retries:
                    break
                continue
        if ev is None:
            stream_done = True
            break
        if ev != "timeout":
            state.feed(ev)
        if once_seconds is not None and time.time() - start >= once_seconds:
            break
        now = time.time()
        if now - last_print >= interval:
            last_print = now
            if not quiet:
                print(state.line(), flush=True)
            if state.finished:
                break
    if not state.finished:
        state.status = status_of(api, ref)
    elif state.errors:
        st = status_of(api, ref)
        if st and st not in ("COMPLETE", "UNKNOWN"):
            state.status = st
    if not quiet:
        print(state.line(), flush=True)
    if download and state.status == "COMPLETE":
        cmd = ["kaggle", "kernels", "output", ref, "-p", download]
        if pattern:
            cmd += ["--file-pattern", pattern]
        if shutil.which("kaggle") is None:
            print("kaggle CLI absent : impossible de télécharger", file=sys.stderr)
            return 1
        if not quiet:
            print("download:", " ".join(cmd), flush=True)
        return subprocess.run(cmd).returncode
    return 0


def main():
    ap = argparse.ArgumentParser(description="Suivi images/audio d'un notebook Kaggle.")
    ap.add_argument("kind", choices=["images", "audio", "auto"])
    ap.add_argument("kernel", help="owner/kernel-slug (ou URL Kaggle)")
    ap.add_argument("-f", "--follow", action="store_true", help="suivre en direct jusqu'à la fin")
    ap.add_argument("--interval", type=float, default=10.0, help="intervalle d'affichage (s)")
    ap.add_argument("--once", action="store_true", help="snapshot puis sortie")
    ap.add_argument("--seconds", type=float, default=6.0, help="durée du snapshot (s)")
    ap.add_argument("--json", action="store_true", help="sortie JSON")
    ap.add_argument("--download", help="dossier de téléchargement à la fin")
    ap.add_argument("--file-pattern", help="regex passée à kaggle kernels output")
    ap.add_argument("--retries", type=int, default=8, help="reconnexions max si le flux SSE coupe")
    ap.add_argument("--retry-delay", type=float, default=5.0, help="délai entre reconnexions (s)")
    args = ap.parse_args()

    ref = parse_ref(args.kernel)
    api = auth()
    st = State(args.kind)
    if args.once or not args.follow:
        rc = follow(api, ref, st, args.kind, args.interval, once_seconds=args.seconds,
                    download=args.download, pattern=args.file_pattern, quiet=args.json,
                    retries=args.retries, retry_delay=args.retry_delay)
    else:
        rc = follow(api, ref, st, args.kind, args.interval, download=args.download,
                    pattern=args.file_pattern, quiet=args.json,
                    retries=args.retries, retry_delay=args.retry_delay)
    if args.json:
        print(json.dumps(st.as_json(), ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
