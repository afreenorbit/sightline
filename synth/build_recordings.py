"""Build the synthetic site-walk recording used for "what was decided?".

  python -m synth.build_recordings

Track 02 rule: no recording of real people. The audio is made with Windows text-to-speech voices from the script
below, so every voice is synthetic and every speaker is a role, not a person. The transcript timings are measured
from the generated audio, so "the moment it was said" in a decision points at the right second of the file.

Outputs (all committed):
  data/recordings/walk_01.wav               the synthetic recording (16 kHz mono)
  data/recordings/walk_01.vtt               WebVTT transcript with speaker labels
  data/recordings/walk_01.transcript.json   the same transcript as a `Transcript` (sightline/schemas.py)
  data/recordings/truth/walk_01.json        the decisions a careful listener would record, and how each should resolve
"""
from __future__ import annotations

import json
import pathlib
import subprocess
import tempfile
import wave

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "recordings"
RATE = 16000
GAP_S = 0.45

SPEAKERS = {  # role label -> (Windows voice, speaking rate)
    "S1 site engineer": ("Microsoft David Desktop", 0),
    "S2 MEP supervisor": ("Microsoft Zira Desktop", 0),
    "S3 QA/QC engineer": ("Microsoft David Desktop", -2),
}

SCRIPT = [
    ("S1 site engineer", "Recording the walk of the plant rooms and the electrical room, fifth of December."),
    ("S2 MEP supervisor", "The chiller in the level three plant room is the one ordered for level four. The crane crew put it on the wrong floor."),
    ("S1 site engineer", "Okay. We move that chiller up to the level four plant room on Thursday. The crane is booked for Thursday morning."),
    ("S3 QA/QC engineer", "Until it is moved, keep it on hold. Nobody connects it."),
    ("S2 MEP supervisor", "In the level one electrical room, the Havells MCBs came instead of Siemens. Can we keep them? Same rating."),
    ("S3 QA/QC engineer", "No. Havells is not on the approved makes list. Reject them and return them to the vendor."),
    ("S1 site engineer", "Agreed. Procurement raises the return by Monday."),
    ("S2 MEP supervisor", "That pump in the basement has a faded label. I will take a new photo tomorrow."),
    ("S1 site engineer", "And for the fire pump jockey set, we accept it on concession if the consultant signs off."),
    ("S3 QA/QC engineer", "Last one. Release the hold on DGSET-0203 in the DG yard, it passed."),
    ("S2 MEP supervisor", "Okay. Lunch at one?"),
]

# What a careful listener would record. `resolution` assumes L25, L26 and L31 have been checked first (the demo flow).
TRUTH = {
    "recording_id": "walk_01",
    "assumes_checked": ["L25", "L26", "L31"],
    "decisions": [
        {"seg": "s03", "type": "MOVE", "resolution": "MATCHED", "po": ["PO-1004/2"], "to_location": "L4-PLANT", "due_said": "Thursday"},
        {"seg": "s04", "type": "HOLD", "resolution": "MATCHED", "po": ["PO-1004/2"]},
        {"seg": "s06", "type": "REJECT_AND_RETURN", "resolution": "MATCHED", "po": ["PO-1001/16"], "also_ok_segs": ["s07"]},
        {"seg": "s08", "type": "RESHOOT", "resolution": "AMBIGUOUS", "po": ["PO-1006/1", "PO-1006/2"]},
        {"seg": "s09", "type": "ACCEPT_BY_CONCESSION", "resolution": "UNMATCHED", "po": []},
        {"seg": "s10", "type": "RELEASE_HOLD", "resolution": "MATCHED", "po": ["PO-1002/3"], "note": "conflicts with its FAIL check"},
    ],
    "not_decisions": ["s01", "s02", "s05", "s11"],
}


def _say(text: str, voice: str, rate: int, dest: pathlib.Path) -> None:
    ps = (
        "Add-Type -AssemblyName System.Speech;"
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer;"
        f"$s.SelectVoice('{voice}'); $s.Rate = {rate};"
        f"$f = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo({RATE}, "
        "[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono);"
        f"$s.SetOutputToWaveFile('{dest}', $f); $s.Speak($env:LINE); $s.Dispose()"
    )
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True, env={**__import__("os").environ, "LINE": text})


def _ts(s: float) -> str:
    h, rem = divmod(s, 3600)
    m, sec = divmod(rem, 60)
    return f"{int(h):02d}:{int(m):02d}:{sec:06.3f}"


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "truth").mkdir(exist_ok=True)
    segments, frames, t = [], b"", 0.0
    silence = b"\x00\x00" * int(RATE * GAP_S)
    with tempfile.TemporaryDirectory() as tmp:
        for i, (speaker, text) in enumerate(SCRIPT, 1):
            voice, rate = SPEAKERS[speaker]
            p = pathlib.Path(tmp) / f"{i:02d}.wav"
            _say(text, voice, rate, p)
            with wave.open(str(p), "rb") as w:
                assert (w.getframerate(), w.getsampwidth(), w.getnchannels()) == (RATE, 2, 1)
                pcm = w.readframes(w.getnframes())
            dur = len(pcm) / 2 / RATE
            segments.append({"seg_id": f"s{i:02d}", "start_s": round(t, 2), "end_s": round(t + dur, 2), "speaker": speaker, "text": text})
            frames += pcm + silence
            t += dur + GAP_S
    with wave.open(str(OUT / "walk_01.wav"), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(frames)

    vtt = ["WEBVTT", ""]
    for s in segments:
        vtt += [s["seg_id"], f"{_ts(s['start_s'])} --> {_ts(s['end_s'])}", f"<v {s['speaker']}>{s['text']}", ""]
    (OUT / "walk_01.vtt").write_text("\n".join(vtt), encoding="utf-8", newline="\n")
    transcript = {
        "recording_id": "walk_01", "project_id": "demo_dc_extension",
        "title": "Site walk: plant rooms, L1 electrical room, DG yard (DEMO)",
        "source": "SYNTHETIC: text-to-speech voices reading a written script (synth/build_recordings.py); "
                  "timings measured from the generated audio",
        "audio": "data/recordings/walk_01.wav", "segments": segments,
    }
    (OUT / "walk_01.transcript.json").write_text(json.dumps(transcript, indent=1), encoding="utf-8", newline="\n")
    (OUT / "truth" / "walk_01.json").write_text(json.dumps(TRUTH, indent=1), encoding="utf-8", newline="\n")
    print(f"walk_01: {len(segments)} segments, {t:.1f} s")


if __name__ == "__main__":
    main()
