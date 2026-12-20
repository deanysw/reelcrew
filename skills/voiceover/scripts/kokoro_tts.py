"""Kokoro worker: runs inside ReelCrew's own Kokoro environment (Python 3.10+), started by voice.py.

Reads one JSON object on stdin:
  {"model": "...onnx", "voices": "...bin", "voice": "af_heart", "lang": "en-us", "speed": 1.0,
   "jobs": [{"text": "...", "out": "/path/line-01.wav"}, ...]}
Writes one WAV per job and prints {"ok": true, "made": n}. The model is loaded once for all lines.
"""
import json
import sys

import soundfile as sf
from kokoro_onnx import Kokoro


def main():
    req = json.load(sys.stdin)
    k = Kokoro(req["model"], req["voices"])
    for job in req["jobs"]:
        samples, rate = k.create(job["text"], voice=req["voice"], speed=float(req.get("speed", 1.0)),
                                 lang=req.get("lang", "en-us"))
        sf.write(job["out"], samples, rate)
    print(json.dumps({"ok": True, "made": len(req["jobs"])}))


if __name__ == "__main__":
    main()
