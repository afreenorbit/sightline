"""Mux the recorded screen (out/raw.webm) with the narration WAVs and the site-walk clip, and burn in captions.

usage: python build_demo.py OUT_DIR     (needs ffmpeg on PATH)
Writes OUT_DIR/narration.wav, OUT_DIR/captions.srt, OUT_DIR/siteparakh-demo-draft.mp4 (with captions)
and OUT_DIR/siteparakh-demo-screen-only.mp4 (no audio, no captions: for recording your own voice over it).
"""
import json, pathlib, re, subprocess, sys, wave

HERE = pathlib.Path(__file__).parent
ROOT = HERE.parents[2]
OUT = pathlib.Path(sys.argv[1]).resolve()
SCENES = {s["id"]: s for s in json.loads((HERE / "scenes.json").read_text(encoding="utf-8"))}
TL = json.loads((OUT / "timeline.json").read_text())
WALK = ROOT / "data" / "recordings" / "walk_01.wav"

# spoken spellings -> written captions
CAP = [("I S I", "ISI"), ("I I T", "IIT"), ("Q A", "QA"), ("A I", "AI"), ("M C P", "MCP"), ("A W S", "AWS"),
       ("verify item", "verify_item"), ("get room status", "get_room_status"), ("extract site decisions", "extract_site_decisions"),
       ("non conformance", "non-conformance"), ("held out", "held-out"), ("approved makes list", "approved-makes list"),
       ("eighty eight", "88"), ("Nine of nine", "9 of 9"), ("thirty four of thirty six", "34 of 36"), ("thirty real photo", "30 real-photo"),
       ("fifteen", "15"), ("ten real", "10 real"), ("four tenths of a cent", "$0.004"), ("about six seconds", "about 6 seconds"),
       ("level three", "Level 3"), ("level four", "Level 4"), ("Level three's", "Level 3's"), ("Pass.", "PASS."), ("Fail.", "FAIL."),
       ("a fail", "a FAIL"), ("the fail", "the FAIL"), ("open fail", "open FAIL"), ("false pass", "false PASS"), ("to a pass", "to a PASS"),
       ("that pump", "“that pump”"), ("REST API", "REST API")]


def wav_len(p):
    with wave.open(str(p)) as w:
        return w.getnframes() / w.getframerate()


def ts(t):
    h, r = divmod(t, 3600); m, s = divmod(r, 60)
    return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int(round((s - int(s)) * 1000)):03d}"


def caption(text):
    for a, b in CAP:
        text = text.replace(a, b)
    return text


def chunks(sentence, maxlen=78):
    """split a long sentence at commas/colons into caption-sized pieces"""
    if len(sentence) <= maxlen:
        return [sentence]
    parts, cur = [], ""
    for piece in re.split(r"(?<=[,:;])\s+", sentence):
        if cur and len(cur) + 1 + len(piece) > maxlen:
            parts.append(cur); cur = piece
        else:
            cur = (cur + " " + piece).strip()
    if cur:
        parts.append(cur)
    return parts


srt, n, inputs, delays = [], 1, [], []
for sc in TL["scenes"]:
    wav = HERE / "voice" / f"{sc['id']}.wav"
    dur = wav_len(wav)
    start = sc["start"] + 0.3
    inputs.append(str(wav)); delays.append(start)
    pieces = [c for s in re.split(r"(?<=[.?!])\s+", caption(SCENES[sc["id"]]["say"])) for c in chunks(s)]
    total = sum(len(p) for p in pieces)
    t = start
    for p in pieces:
        d = dur * len(p) / total
        srt.append(f"{n}\n{ts(t)} --> {ts(t + d)}\n{p}\n"); n += 1; t += d
(OUT / "captions.srt").write_text("\n".join(srt), encoding="utf-8")

clip = TL.get("clip")
cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error"]
for i in inputs:
    cmd += ["-i", i]
filt = [f"[{k}:a]aresample=48000,adelay={int(d * 1000)}:all=1[a{k}]" for k, d in enumerate(delays)]
labels = [f"[a{k}]" for k in range(len(inputs))]
if clip:
    cmd += ["-i", str(WALK)]
    k = len(inputs)
    filt.append(f"[{k}:a]atrim={clip['start']}:{clip['end']},asetpts=PTS-STARTPTS,aresample=48000,volume=1.1,adelay={int(clip['at'] * 1000)}:all=1[a{k}]")
    labels.append(f"[a{k}]")
filt.append("".join(labels) + f"amix=inputs={len(labels)}:normalize=0,apad,atrim=0:{TL['total']}[out]")
cmd += ["-filter_complex", ";".join(filt), "-map", "[out]", "-ac", "2", str(OUT / "narration.wav")]
subprocess.run(cmd, check=True)

style = ("FontName=Segoe UI,FontSize=15,PrimaryColour=&H00FFFFFF,BackColour=&H99172E38,OutlineColour=&H99172E38,"
         "BorderStyle=3,Outline=6,Shadow=0,MarginV=22,Alignment=2")
vf = f"scale=1920:1080:flags=lanczos,subtitles=captions.srt:force_style='{style}'"
subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", "raw.webm", "-i", "narration.wav", "-vf", vf,
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
                "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", "siteparakh-demo-draft.mp4"], check=True, cwd=OUT)
subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", "raw.webm", "-vf", "scale=1920:1080:flags=lanczos",
                "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30", "-an",
                "-movflags", "+faststart", "siteparakh-demo-screen-only.mp4"], check=True, cwd=OUT)
print("built", OUT / "siteparakh-demo-draft.mp4")
