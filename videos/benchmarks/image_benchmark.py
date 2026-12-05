#!/usr/bin/env python3
"""CPU benchmark for Chitra Tiny. Writes raw samples and machine-readable metrics."""
from __future__ import annotations
import argparse, json, platform, sys, time
from pathlib import Path

def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",required=True)
    ap.add_argument("--output",default="videos/benchmark-output/image")
    ap.add_argument("--steps",type=int,default=25)
    args=ap.parse_args()
    source,output=Path(args.source).resolve(),Path(args.output)
    output.mkdir(parents=True,exist_ok=True)
    sys.path.insert(0,str(source))
    import torch
    from chitra_tiny import ChitraTiny
    started=time.perf_counter()
    pipe=ChitraTiny.from_pretrained("udgamlabs/Chitra-Tiny",device="cpu")
    load_seconds=time.perf_counter()-started
    prompts=[
      "cinematic wide photograph of a lone person standing on a mountain ridge at sunrise, atmospheric light, realistic photography",
      "cinematic photograph of a quiet empty city street after rain at blue hour, reflections, realistic photography",
    ]
    rows=[]
    for index,prompt in enumerate(prompts,1):
      t0=time.perf_counter()
      image=pipe(prompt,n=1,guidance=5,steps=args.steps,seed=100+index)[0]
      elapsed=time.perf_counter()-t0
      path=output/f"chitra-sample-{index}.png"; image.save(path)
      rows.append({"prompt":prompt,"seconds":round(elapsed,3),"file":path.name,
                   "width":image.width,"height":image.height})
      print(f"sample {index}: {elapsed:.2f}s -> {path}",flush=True)
    report={"model":"UdgamLabs/Chitra-Tiny","license":"Apache-2.0 (verify upstream before release)",
      "device":"cpu","python":sys.version,"platform":platform.platform(),"torch":torch.__version__,
      "load_seconds":round(load_seconds,3),"steps":args.steps,"samples":rows,
      "total_inference_seconds":round(sum(x["seconds"] for x in rows),3),
      "quality_review_required":True,
      "known_limitations":["256x256 output","weak multi-object/count/position fidelity","no built-in image safety filter"]}
    (output/"report.json").write_text(json.dumps(report,indent=2)+"\n")
    print(json.dumps(report,indent=2)); return 0

if __name__=="__main__":
    raise SystemExit(main())
