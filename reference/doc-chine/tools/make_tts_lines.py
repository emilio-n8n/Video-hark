#!/usr/bin/env python3
"""Fabrique kaggle/tts_lines.json depuis script/paras.json.

Applique un fichier de réécritures phonétiques pour la voix (sigles, noms de
modèles, unités) sans toucher au script affiché ni aux sous-titres.

Usage :
  python3 tools/make_tts_lines.py [--rewrites kaggle/tts_rewrites.json]
  # par défaut : kaggle/tts_rewrites.json s'il existe, sinon aucune réécriture

Format du fichier de réécritures (dict ou liste de paires) :
  {"BYD": "B-Y-D", "R1": "R-1", "H100": "H cent"}
  [["BYD", "B-Y-D"], ["R1", "R-1"]]
Les motifs les plus longs sont appliqués d'abord.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PARAS = ROOT / "script" / "paras.json"
DEFAULT_MAP = ROOT / "kaggle" / "tts_rewrites.json"
OUT = ROOT / "kaggle" / "tts_lines.json"


def load_map(path: Path):
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        pairs = list(data.items())
    else:
        pairs = [(a, b) for a, b in data]
    # motifs les plus longs d'abord
    return sorted(pairs, key=lambda p: len(p[0]), reverse=True)


def rewrite(text: str, pairs) -> str:
    for old, new in pairs:
        text = text.replace(old, new)
    return text


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rewrites", type=Path, default=DEFAULT_MAP)
    args = ap.parse_args()
    pairs = load_map(args.rewrites)
    paras = json.loads(PARAS.read_text(encoding="utf-8"))
    lines = []
    for pi, part in enumerate(paras):
        for li, line in enumerate(part["lines"]):
            lines.append({"id": f"p{pi}_l{li:02d}", "para": pi,
                          "text": rewrite(line, pairs)})
    OUT.write_text(json.dumps(lines, ensure_ascii=False, indent=1), encoding="utf-8")
    words = sum(len(x["text"].split()) for x in lines)
    print(f"{len(lines)} lignes, {words} mots -> {OUT}")
    rest = [x for x in lines if re.search(r"\d", x["text"])]
    if rest:
        print(f"{len(rest)} ligne(s) avec des chiffres restants (noms/unités à réécrire) :")
        for x in rest[:20]:
            print(" ", x["id"], x["text"])


if __name__ == "__main__":
    main()
