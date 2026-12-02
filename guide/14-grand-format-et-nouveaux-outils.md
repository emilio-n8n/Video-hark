# 14 — Grand format 14–16 min, Krea 2, voix clonée, archives et nouveaux outils

Ce chapitre ajoute ce qui n'existait pas dans le guide initial (calibré pour 5–6 min) :
le format long, **Krea 2** pour les images, le **clonage d'une voix réelle** avec Qwen3-TTS,
la **QA Groq**, les **photos/archives** et les **extraits vidéo** dans le moteur de rendu.

Il ne remplace pas les étapes 01–13 : il les étend. En cas d'erreur, voir `12-depannage.md`.

---

## A. Passer en grand format (14–16 min)

### Budgets mesurés / recommandés

| Élément | Film 5–6 min | Grand format 14–16 min |
|---|---|---|
| Mots lus | ~800 | **~1 900–2 100** |
| Phrases (une par ligne) | ~65 | **~200–230** |
| Parties | accroche + 5 chapitres | accroche + **6 chapitres** (ou 7) |
| Scènes | 24 | **~45–50** (20–25 s par scène) |
| Images | 34 | **~50–60** (20 décors + 35 découpes) |
| Durée TTS | 15–25 min | **60–90 min** |
| Génération images | 10 h (Qwen-Image) | **~70–90 min** (Krea 2) |
| Rendu + encodage | ~17 min | **~45–70 min** (2 CPU) |

### Règles de structure

- Garder **une accroche + 6 chapitres** : le dernier chapitre (« ce que ça change ») contient les limites et la boucle finale.
- La relance (`re-hook`) tombe vers **50–60 %** du film, au début du chapitre 3 ou 4.
- Une seule vraie question, à la fin ; appel au commentaire avec **un mot exact**.
- Chaque chapitre doit avoir **au moins 2 faits chiffrés** et **2–3 scènes**.
- Les cartes de chapitre sont des `chapter_card(n, titre, at, until)` ; laisser 2,5 s entre chapitres.

### Conséquence sur `scenes.py`

- `TOTAL = E('<dernière phrase>') + 2.5`.
- Une scène toutes les ~20 s, 3 à 6 éléments par scène.
- Réutiliser les décors : un décor peut servir 2 à 4 scènes ; une découpe peut revenir.
- Rien d'important sous `y ≈ 900` (sous-titres).

---

## B. Images avec Krea 2 (Kaggle, local)

### Modèle et moteur

| Élément | Valeur |
|---|---|
| Modèle | **Krea-2-Turbo** (12,8 Md, DiT, 8 steps distillés) |
| Poids | `DeepBeepMeep/krea-2` → `Krea2Turbo_quanto_bf16_int8.safetensors` (~12,6 Go, INT8) |
| Encodeur texte | `Qwen3-VL-4B-Instruct` INT8 (~4,4 Go) |
| VAE | `DeepBeepMeep/Qwen_image` → `qwen_vae.safetensors` |
| Moteur | **Wan2GP** (commit épinglé), `mmgp==3.8.1`, profil `profile_no=2`, INT8 |
| GPU | 2 × Tesla T4 (15 360 MiB), FP16 |
| Clé API | **aucune** : tout tourne sur la machine Kaggle |
| Licence | **Krea 2 Community License v1** (voir § B.5) |

### Temps réels (T4×2, 8 steps, NAG 1.5)

| Taille | Temps/image |
|---|---|
| 1664×928 (décor 16:9) | **91–97 s** |
| 1472×832 (objet large) | **70–74 s** |
| 1024×1024 (découpe) | **57–61 s** |
| 832×1248 (objet haut) | **57–61 s** |
| 576×1024 (9:16) | 21–24 s |

**Le « ~30 s/image » ne vaut qu'en 576×1024.** Pour 55 images 16:9/découpes, compter **~70–90 min** + 3–5 min de setup. Ne pas lancer 2 notebooks Krea en parallèle : le quota double.

### Prompts

Format identique au guide 06 :

```text
<subject> [+ <CHROMA> si découpe]
Style: <STYLE>
```

- `STYLE` = collage papier Vox (identique pour toutes les images).
- `CHROMA` = fond vert pur pour les découpes.
- **Aucun texte, logo, chiffre ou visage réel** dans l'image ; les textes sont ajoutés au montage.
- Une découpe = **un seul objet** ; pour plusieurs objets, réutiliser la même découpe.
- Décors : laisser le **centre vide et calme** pour poser compteurs et bandes.

### Notebook Krea (4 cellules utiles)

1. **Environnement** : cloner Wan2GP au commit épinglé, installer `mmgp`, `comfy-kitchen`, etc. ; patch FP16 pour T4 (ne jamais convertir les poids INT8).
2. **Poids** : télécharger les 9 fichiers dans `/kaggle/tmp/models` (pas `/kaggle/working`, limite 20 Go), symlinks dans `Wan2GP/ckpts`.
3. **Shots** : écrire `/kaggle/working/shots_krea.json` = `[{name, seed, w, h, prompt}]`.
4. **Batch** : `%%writefile run_krea_turbo.py` (script éprouvé) puis `python -u run_krea_turbo.py --batch`.

**Pièges :**
- Le batch via Gradio peut générer les images mais **ne pas les copier** (parsing `gallery`) → utiliser le batch direct `Image.save` dans `/kaggle/working/img/<name>.png`.
- La liste des sorties est paginée par 500 ; utiliser `--file-pattern '^img/.*\.png$'` ou un client qui suit `nextPageToken`.
- Vérifier dans le log : `mmgp profile applied`, `PRE-FLIGHT OK`, `IMG i/N`, `BATCH DONE N of N`.

### Récupération

```bash
kaggle kernels output <owner>/<slug-krea> -p /tmp/krea_out --file-pattern '^img/.*\.png$'
mkdir -p images && cp /tmp/krea_out/img/*.png images/
```

### Sauvegarde au fil de l'eau (recommandé)

Le téléchargement groupé à la fin est le point fragile : un `429` sur `ListKernelSessionOutput`, un kernel tué par le quota ou une coupure, et les 55 images sont à refaire. Dès qu'une image est écrite, **l'envoyer ailleurs** :

```python
# dans run_krea_turbo.py, juste après img.save(...)
from huggingface_hub import HfApi
api = HfApi(token=os.environ["HF_TOKEN"])
api.create_repo("owner/doc-images", repo_type="dataset", private=True, exist_ok=True)
api.upload_file(
    path_or_fileobj=str(dest), path_in_repo=f"img/{name}.png",
    repo_id="owner/doc-images", repo_type="dataset",
)
```

- `HF_TOKEN` dans les **secrets Kaggle** (jamais dans le notebook) ; dépôt **privé**.
- Écrire aussi `manifest.jsonl` (`name`, `seed`, `width`, `height`, `date`) et le pousser à chaque image : on sait exactement ce qui est fait.
- Au démarrage, lire le manifeste du dépôt et **sauter les noms déjà présents** : reprise après crash sans doublon.
- Le téléchargement final ne sert plus qu'à récupérer l'ensemble d'un coup ; chaque image existe déjà sur HF.

Sans HF, un second kernel « récupérateur » qui copie la sortie au fil de l'eau est moins fiable : les sorties Kaggle ne sont souvent listées qu'à la fin. Le dépôt privé est la sauvegarde réellement incrémentale.

### Licence Krea 2

- **Krea 2 Community License v1** : usage commercial autorisé si le chiffre d'affaires annuel de l'entreprise et de ses affiliés est **< 1 M$ US** sur 12 mois glissants. Au-delà : licence entreprise.
- Les **outputs** appartiennent à l'utilisateur.
- Mention « **images générées par IA** » obligatoire.
- Le script Krea est adapté d'un notebook **AIQUEST Academy** (« © All rights reserved ») : créditer AIQUEST et vérifier l'autorisation si le code est redistribué.
- Le miroir `DeepBeepMeep` est public, mais **la licence Krea s'applique quand même**.

---

## C. Voix clonée avec Qwen3-TTS + QA Groq

### Modèle

| Élément | Valeur |
|---|---|
| Modèle | `Qwen/Qwen3-TTS-12Hz-1.7B-Base` (1,7 Md, 12 Hz) |
| Licence | **Apache-2.0** |
| Entrée | clip de référence **5–30 s**, une seule voix, + **transcription exacte** |
| Sortie | WAV **PCM 16 bits, mono, 24 000 Hz** |
| Mode | `x_vector_only_mode=False` (timbre + prosodie) |

### Préparer l'échantillon

1. Décoder l'audio en 44,1 kHz stéréo.
2. Séparer la voix si musique de fond : **Demucs `htdemucs_ft`** (voix −24 dB, accompagnement −35 dB).
3. Transcrire mot à mot (Whisper turbo) et choisir un segment **propre de 5–30 s** ; le texte de référence doit correspondre **exactement** au segment.
4. Normaliser à 0,89 de crête, fondu 30 ms, exporter en WAV mono 24 kHz.
5. **Dataset Kaggle privé** : `voix-clean.wav`, `ref.txt`, `tts_lines.json` (et éventuellement le MP3 d'origine). Ne jamais publier la voix.

### Notebook TTS (minimal)

```python
base = Qwen3TTSModel.from_pretrained(
    "Qwen/Qwen3-TTS-12Hz-1.7B-Base",
    device_map="cuda:0", dtype=torch.float16, attn_implementation="sdpa",
)
prompt = base.create_voice_clone_prompt(
    ref_audio="/kaggle/input/<dataset>/voix-clean.wav",
    ref_text=open("/kaggle/input/<dataset>/ref.txt").read().strip(),
    x_vector_only_mode=False,
)
for L in lines:
    torch.manual_seed(11)
    with torch.inference_mode():
        wavs, sr = base.generate_voice_clone(
            text=L["text"], voice_clone_prompt=prompt, language="French",
        )
    sf.write(f"/kaggle/working/tts/lines/{L['id']}.wav", wavs[0], sr)
```

**Débit mesuré :** 66 lignes ≈ 21 min (3 prises max + QA Whisper) ; 227 lignes en **une prise** ≈ **60–75 min**. Les phrases courtes prennent 1,5–6 s.

### QA avec Groq `whisper-large-v3`

Le notebook peut faire un QA Whisper sur GPU, mais il consomme le GPU. Plus rapide et moins cher : télécharger les WAV et lancer en local :

```bash
export GROQ_API_KEY=...          # ou ~/.groq/api_key
python3 tools/transcribe_groq.py tts/lines \
  --expected script/paras.json --out tts/qa_groq.json
```

- 4 requêtes parallèles, retries 429, CER vs `paras.json`.
- 3 000 requêtes/jour en plan gratuit : 227 phrases + retakes tiennent largement.
- Les nombres écrits en lettres peuvent gonfler le CER : lire la transcription, pas seulement le score.
- Retaker seulement les phrases réellement fautives (couper un mot parasite avec `cut_audio.py` ou régénérer la ligne avec un autre seed).

### Alternative Drama 3 (non retenue pour le grand format)

Fish Audio **Drama 3** (`fishaudio/drama-3-int4`, 35B MoE, 3B actifs, int4, ~22 Go) donne une voix plus expressive, mais :
- setup + poids ~22 Go, RTF mesuré **~4,4** ; 16 min d'audio ≈ **75 min** de GPU, et le batch par ligne ajoute les préfills ;
- licence `other` à vérifier avant usage commercial.
Qwen3-TTS reste le choix par défaut pour un documentaire de 14–16 min. Drama 3 peut être utilisé pour un court métrage ou si la direction artistique exige des émotions marquées.

**Consentement :** ne cloner que la voix d'une personne qui a donné son accord ; garder l'échantillon et le dataset privés.

---

## D. Photos d'archives et extraits vidéo dans le moteur

### Ce qui a été ajouté à `vx.py`

- `paperize(im, strength, seed)` : dither 1 bit, encre/crème, texture papier.
- `photo_img(name, h, border, strength)` : photo d'archive encadrée, ombre portée.
- `Photo(name, x, y, h, at, until, ...)` : item de photo (comme `Cut`, sans chroma).
- `clip_frame(name, k, h)` : charge la frame `k+1` (ffmpeg numérote à partir de 1).
- `VideoPlate(name, x, y, h, at, until, ...)` : extrait vidéo encadré papier, dessiné **après le décor et avant les items**.

### Extraire les clips

```bash
python3 tools/prepare_clips.py mon-clip
# lit assets/video/mon-clip.mp4
# écrit build/vidcache/mon-clip/f00001.jpg ... + meta.json
```

Puis dans `scenes.py` :

```python
def sc(a, plate_, items, ..., vplate=None):
    S_.append(dict(..., vplate=vplate))
```

et `render.py` :

```python
fr = draw_plate(...).convert('RGBA')
if s.get('vplate'):
    s['vplate'].draw(fr, tq, cam)
for it in s['items']:
    it.draw(fr, tq, cam)
```

Exemple :

```python
sc(T('p1_l10') - 0.15, 'plate-map', [...],
   vplate=VideoPlate('mon-clip', 960, 560, 320, at=T('p1_l10') + 0.2, until=T('p1_l14')))
```

### Droits et crédits

- Privilégier **domaine public** (gouvernement US) et **CC0/CC BY** (Wikimedia, DOE, CBP).
- **Éviter C-SPAN** pour un documentaire (licence spécifique) ; éviter Reuters/AP/AFP/Getty/Shutterstock non licenciés.
- YouTube : extraits **courts (≤ 30 s cumulés par source), muets, transformés** (halftone/papier), crédités ; usage éditorial/fair use.
- Tenir `assets/rights.csv` : nom, type, URL, licence, auteur, crédit, chapitre.
- Créditer dans la description YouTube et au générique ; mention « images générées par IA ».
- Pas de visage réel identifiable dans les images Krea ; pas de logo de marque dans les images.

---

## E. Outils ajoutés

| Outil | Rôle |
|---|---|
| `tools/transcribe_groq.py` | QA voix Groq `whisper-large-v3`, CER vs `paras.json` |
| `tools/make_tts_lines.py` | `paras.json` → `kaggle/tts_lines.json` + réécritures phonétiques |
| `tools/prepare_clips.py` | vidéo → JPEG 12 fps + `meta.json` pour `VideoPlate` |
| `tools/kaggle_progress.py` | suivi images/audio d'un kernel : faites/total, reste, ETA, `--follow`, `--json`, `--download` |
| `guide/templates/tts_rewrites.example.json` | exemple de réécritures (sigles, modèles, unités) |
| `assemble.sh` (variables) | `PREVIEW_SCALE`, `PREVIEW_BR`, `PREVIEW_MAX`, `PREVIEW_BUF` pour l'aperçu long format |

Exemple de réécritures :

```json
{"BYD": "B-Y-D", "R1": "R-1", "H100": "H cent", "GPT-6.2": "G P T six point deux"}
```

`make_tts_lines.py` applique les motifs les plus longs d'abord et signale les chiffres restants.

### Suivi standardisé d'un kernel

```bash
# snapshot images
python3 tools/kaggle_progress.py images owner/mon-kernel-krea

# suivi live + téléchargement des PNG à la fin
python3 tools/kaggle_progress.py images owner/mon-kernel-krea --follow \
  --download /tmp/img --file-pattern '^img/.*\.png$'

# audio
python3 tools/kaggle_progress.py audio owner/mon-kernel-tts --follow
python3 tools/kaggle_progress.py auto owner/mon-kernel-tts --json
```

Sortie type :

```text
Images 33/55 60.0% | 72.3 s/img | reste 22 | ETA 26.5 min | écoulé 43.9 min | RUNNING
Audio 227/227 100.0% | 7.4 s/ligne | reste 0 | ETA 0.0 min | audio 787s | COMPLETE
```

Le script lit le flux SSE de Kaggle (avec timestamps) : l'ETA audio utilise le débit récent, pas le temps de setup. Il se reconnecte automatiquement si le flux coupe (`--retries`, `--retry-delay`). Token : `KAGGLE_API_TOKEN`, sinon `~/.kaggle/pat` ou `~/.kaggle/access_token`. Aucun secret n'est écrit.

### Sorties bloquées (429) : kernel de staging

`ListKernelSessionOutput` peut renvoyer `429 Too Many Requests` (ou une liste vide) alors que le kernel est `COMPLETE`. Ne pas relancer le calcul : créer un kernel `*-stage` privé, sans GPU, qui a les kernels producteurs dans `kernel_sources` et copie seulement ce qu'on veut dans `/kaggle/working` :

```python
# doc-ia-chine-stage.ipynb
import glob, os, shutil
from pathlib import Path
out = Path('/kaggle/working')
(out / 'img').mkdir(exist_ok=True)
for p in glob.glob('/kaggle/input/**/img/*.png', recursive=True):
    shutil.copy(p, out / 'img' / os.path.basename(p))
print('IMG', len(glob.glob('/kaggle/input/**/img/*.png', recursive=True)))
```

```json
"kernel_sources": ["owner/mon-kernel-krea", "owner/mon-kernel-tts-retake"],
"enable_gpu": false
```

`kaggle kernels output owner/mon-kernel-stage -p /tmp/stage_out` fait alors **une seule** requête de sortie, sans pagination. Vérifier les nombres avant de copier dans le film (55 PNG, 227 WAV), puis garder le staging privé : il ne sert qu'à ça.

### Logs Kaggle en direct

```bash
kaggle kernels logs <owner>/<slug> --follow
```

- Fonctionne pendant `RUNNING` (le CLI utilise `/api/v1/kernels/logs/stream/...`).
- L'API `kernels logs` sans `--follow` ne renvoie rien avant la fin.
- Les sorties ne sont listées qu'à la fin ; ne pas relancer un kernel qui tourne.

---

## F. Pièges nouveaux (à ajouter à 12)

| Symptôme | Cause | Solution |
|---|---|---|
| `No kernel name found in notebook` (papermill) | notebook généré sans `kernelspec` | copier `metadata.kernelspec` (`name: python3`) d'un notebook qui marche |
| Krea : `BATCH DONE 34 of 34` alors qu'on attend 55 | on regarde l'ancien notebook / l'ancien `shots_krea.json` | vérifier le titre et le log `IMG i/55`, les noms des plans |
| Krea : images générées mais `images: []` | batch Gradio, parsing `gallery` | utiliser `--batch` + `Image.save` |
| `f00000.jpg` introuvable | ffmpeg numérote à partir de 1 | `clip_frame` lit `k+1` ou `-start_number 0` |
| Qwen : `Output 0 B` pendant 20 min | téléchargement/install du modèle, pas encore de WAV | attendre `lignes: N` / `prompt clone prêt` / `[i/N]` |
| Groq : 413/25 Mo | audio trop long | découper en chapitres ou rééchantillonner |
| Deux notebooks GPU : quota doublé | 2 sessions simultanées | garder 2 max, surveiller le quota hebdomadaire |
| Log API vide alors que le kernel tourne | logs live non exposés par l'API simple | `kaggle kernels logs ... --follow` |
| `429` sur `ListKernelSessionOutput`, sorties inaccessibles | trop de requêtes de liste / pagination | kernel de staging qui copie dans `/kaggle/working` (section E), puis `kaggle kernels output` une fois |
| Kernel Krea tué en cours de batch, 55 images à refaire | aucune sauvegarde incrémentale | pousser chaque PNG + `manifest.jsonl` vers un dataset HF privé dès qu'il est écrit (section B) |

---

## G. Checklist grand format

- [ ] 1 accroche + 6 chapitres, ~2 000 mots, ~200–230 phrases.
- [ ] `paras.json` + `kaggle/tts_lines.json` (réécritures) + dataset voix **privé**.
- [ ] Voix clonée : 227 WAV 24 kHz mono, QA Groq, retakes ciblés.
- [ ] Krea 2 : 50–60 images, 20 décors + 35 découpes, toutes regardées.
- [ ] Licence Krea (< 1 M$), mention IA, crédit AIQUEST.
- [ ] Photos/vidéos : droits, `assets/rights.csv`, crédits, extraits courts et muets.
- [ ] `scenes.py` : 45–50 scènes, 20–25 s, `vplate` si extraits.
- [ ] `assemble.sh` : aperçu long format avec `PREVIEW_SCALE=960:540 PREVIEW_BR=320k`.
- [ ] Contrôle 09 + checklist 13 + `LICENSE-NOTES.md` à jour.

---

*Ce chapitre est né des corrections faites sur un film de 16 min : le guide 00–13 reste la référence pour le format court ; 14 est la variante long format et archives.*
