"""Explicit checksum-verified public model preparation; no inference or devices."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.request
from uuid import uuid4

from r3x.adapters.voice import MODEL_SHA256
from r3x.adapters import laughter
from r3x.settings import ScratchPaths


ASSETS=(
    ("campplus.onnx","https://github.com/k2-fsa/sherpa-onnx/releases/download/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx",MODEL_SHA256),
)


BASE = f"https://huggingface.co/zencastr/laughter-detection/resolve/{laughter.REVISION}/"
LAUGHTER = (
    ("laughter/LICENSE", BASE+"LICENSE", "c909fa17abe1fe39791a4ea4aedc228a8f1750fca4bb3f7cb8c444069349bd20"),
    ("laughter/LICENSE-EAT", BASE+"LICENSE-EAT", "f311fccd1f7ce6393cd743ab1135f62f9487e2d54f787b7d3399b6793df649c5"),
    ("laughter/model.onnx", BASE+"model.onnx", laughter.SHA256),
)


def digest(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--laughter-only", action="store_true", help="Only install the laughter model and notices")
    args = parser.parse_args()
    paths=ScratchPaths.for_project(Path(__file__).resolve().parents[1])
    paths.prepare()
    root=paths.root/"models"
    if root.resolve()!=root:raise ValueError("ModelDirectoryLinked")
    root.mkdir(exist_ok=True,mode=0o700)
    evidence=[]
    for name,url,expected in (LAUGHTER if args.laughter_only else ASSETS + LAUGHTER):
        path=root/name
        if path.resolve()!=path:raise ValueError("ModelFileLinked")
        path.parent.mkdir(exist_ok=True, mode=0o700)
        if not path.exists():
            temporary=root/(uuid4().hex+".download")
            try:
                with urllib.request.urlopen(url,timeout=90) as response,temporary.open("xb") as handle:
                    total=0
                    while chunk:=response.read(1024*1024):
                        total+=len(chunk)
                        if total > (362287206 if name == "laughter/model.onnx" else 50*1024*1024):raise ValueError("ModelDownloadTooLarge")
                        handle.write(chunk)
                if digest(temporary)!=expected:raise ValueError("ModelDigestMismatch")
                temporary.rename(path)
            finally:
                temporary.unlink(missing_ok=True)
        if digest(path)!=expected:raise ValueError("ExistingModelDigestMismatch")
        evidence.append({"file":name,"source":url,"sha256":expected,"bytes":path.stat().st_size})
    (paths.root/("laughter-models.json" if args.laughter_only else "core-models.json")).write_text(json.dumps(evidence,indent=2))
    print(json.dumps({"verified_models":[a["file"] for a in evidence],"devices_opened":False}))


if __name__=="__main__":
    main()
