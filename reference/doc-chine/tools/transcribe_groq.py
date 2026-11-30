#!/usr/bin/env python3
"""Transcription batch avec Groq Whisper large-v3.

Lit la clé dans GROQ_API_KEY ou ~/.groq/api_key (jamais dans le dépôt).
Usage:
  python3 transcribe_groq.py <fichier_ou_dossier> [--language fr] [--out resultats.json]
       [--model whisper-large-v3] [--workers 4] [--expected paras.json]

Sortie: JSON (liste {file, text, ok, error}) + tableau lisible sur stdout.
Avec --expected, compare chaque transcription au texte attendu (CER) et
signale les phrases douteuses (seuil 0.12, comme le notebook TTS).
"""
import argparse
import concurrent.futures
import difflib
import json
import os
import re
import sys
import time
import unicodedata
from pathlib import Path

import httpx

AUDIO_EXT = {".wav", ".mp3", ".flac", ".m4a", ".ogg", ".opus", ".webm"}
GROQ_URL = "https://api.groq.com/openai/v1/audio/transcriptions"


def read_key() -> str:
    key = os.environ.get("GROQ_API_KEY", "").strip()
    if key:
        return key
    p = Path.home() / ".groq" / "api_key"
    if p.exists():
        return p.read_text(encoding="utf-8").strip()
    sys.exit("Clé absente : exporte GROQ_API_KEY ou crée ~/.groq/api_key")


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s.lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def cer(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a and not b:
        return 0.0
    return 1.0 - difflib.SequenceMatcher(None, a, b).ratio()


def transcribe_one(client: httpx.Client, key: str, path: Path, model: str, language: str) -> dict:
    last_err = None
    for attempt in range(5):
        try:
            with path.open("rb") as fh:
                r = client.post(
                    GROQ_URL,
                    headers={"Authorization": f"Bearer {key}"},
                    files={"file": (path.name, fh, "application/octet-stream")},
                    data={
                        "model": model,
                        "language": language,
                        "response_format": "json",
                        "temperature": "0",
                    },
                )
            if r.status_code == 200:
                return {"file": path.name, "text": r.json().get("text", "").strip(), "ok": True}
            if r.status_code in (429, 500, 502, 503, 504):
                wait = float(r.headers.get("retry-after", 2 ** attempt))
                time.sleep(min(wait, 30))
                last_err = f"HTTP {r.status_code}"
                continue
            return {"file": path.name, "text": "", "ok": False, "error": f"HTTP {r.status_code}: {r.text[:300]}"}
        except Exception as e:  # réseau, timeout
            last_err = str(e)
            time.sleep(min(2 ** attempt, 15))
    return {"file": path.name, "text": "", "ok": False, "error": last_err or "échec"}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("input")
    ap.add_argument("--language", default="fr")
    ap.add_argument("--model", default="whisper-large-v3")
    ap.add_argument("--out", default="groq_whisper.json")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--expected", help="JSON paras.json pour comparer (CER)")
    args = ap.parse_args()

    src = Path(args.input)
    files = sorted(p for p in ([src] if src.is_file() else src.rglob("*"))
                   if p.is_file() and p.suffix.lower() in AUDIO_EXT)
    if not files:
        sys.exit(f"Aucun fichier audio dans {src}")

    key = read_key()
    results = []
    with httpx.Client(timeout=120.0) as client:
        with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
            futs = {ex.submit(transcribe_one, client, key, p, args.model, args.language): p for p in files}
            for fut in concurrent.futures.as_completed(futs):
                res = fut.result()
                results.append(res)
                print(f"{res['file']:<20} {'OK ' if res['ok'] else 'ERR'} {res.get('text','')[:90]}", flush=True)

    results.sort(key=lambda r: r["file"])
    Path(args.out).write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")

    if args.expected:
        paras = json.loads(Path(args.expected).read_text(encoding="utf-8"))
        expected = {}
        for pi, p in enumerate(paras):
            for li, line in enumerate(p["lines"]):
                expected[f"p{pi}_l{li:02d}"] = line
        print("\nCER:")
        bad = []
        for r in results:
            stem = Path(r["file"]).stem
            exp = expected.get(stem)
            if exp is None:
                continue
            score = cer(exp, r.get("text", ""))
            flag = "BAD" if score > 0.12 else "ok"
            if flag == "BAD":
                bad.append((stem, score, exp, r.get("text", "")))
            print(f"{stem:<10} {score:.3f} {flag}")
        if bad:
            print("\nPhrases à vérifier :")
            for stem, score, exp, got in bad:
                print(f"- {stem} ({score:.3f})\n  attendu : {exp}\n  obtenu  : {got}")
    print(f"\n{len(results)} fichier(s) -> {args.out}")


if __name__ == "__main__":
    main()
