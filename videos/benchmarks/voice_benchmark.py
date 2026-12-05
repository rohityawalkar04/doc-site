#!/usr/bin/env python3
"""Kokoro CPU TTS benchmark. Saves an unprocessed WAV for human listening."""
from __future__ import annotations
import json, platform, sys, time
from pathlib import Path
import numpy as np
import soundfile as sf

def main() -> int:
    output=Path("videos/benchmark-output/voice"); output.mkdir(parents=True,exist_ok=True)
    import torch
    from kokoro import KPipeline
    started=time.perf_counter()
    pipe=KPipeline(lang_code="a",repo_id="hexgrad/Kokoro-82M")
    load_seconds=time.perf_counter()-started
    sample=("You do not need another perfect plan. You need one honest action that "
      "you can repeat tomorrow. Progress becomes visible when your promises turn into evidence.")
    t0=time.perf_counter(); chunks=[]
    for _,_,audio in pipe(sample,voice="am_michael",speed=1.0):
      chunks.append(np.asarray(audio,dtype=np.float32))
    inference_seconds=time.perf_counter()-t0
    if not chunks: raise RuntimeError("Kokoro returned no audio chunks")
    audio=np.concatenate(chunks); path=output/"kokoro-am-michael.wav"
    sf.write(path,audio,24000); duration=len(audio)/24000
    report={"model":"hexgrad/Kokoro-82M","license":"Apache-2.0 (verify upstream before release)",
      "voice":"am_michael","language":"American English","device":"cpu","python":sys.version,
      "platform":platform.platform(),"torch":torch.__version__,"load_seconds":round(load_seconds,3),
      "inference_seconds":round(inference_seconds,3),"audio_seconds":round(duration,3),
      "real_time_factor":round(inference_seconds/max(duration,0.001),3),"file":path.name,
      "quality_review_required":True}
    (output/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2)); return 0

if __name__=="__main__":
    raise SystemExit(main())
