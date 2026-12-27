#!/bin/bash
# Public downloads only. Never reads recordings or modifies the live venv.
set -eu
cd "$(dirname "$0")/.."
base=local/asr-test
mkdir -p "$base"
.venv/bin/python -m pip install --no-deps --upgrade --target "$base/packages" \
    parakeet-mlx==0.8.2 dacite==1.9.2 sherpa-onnx==2.0.4 sherpa-onnx-core==2.0.4

fetch() {
    local folder="$base/$1" url="https://huggingface.co/$2/resolve/$3" file
    shift 3
    mkdir -p "$folder"
    for file in "$@"; do
        if [ ! -s "$folder/$file" ]; then
            curl --fail --location --retry 3 "$url/$file" -o "$folder/$file.part"
            mv "$folder/$file.part" "$folder/$file"
        fi
    done
}
fetch fluid FluidVoice-Labs/fluid-speech-pro-mlx aeb1d4e43487586b15d86c0a1dd4511e1cf6b7a0 fluid_speech_mlx.py config.json model.8bit.safetensors
fetch granite ibm-granite/granite-speech-5.0-470m-turboctc b8e0718e5b6d70b2e079add8a07c7689c95b89f1 config.json tokenizer.json tokenizer_config.json processor_config.json generation_config.json model.safetensors
fetch qvac mujoosmanovic/sherpa-onnx-transcribepsy2-0.6b-int8 baa9bdcd8521cbe1f3885c204c16646502872a74 tokens.txt decoder.int8.onnx joiner.int8.onnx encoder.int8.onnx
cd "$base"
shasum -a 256 --check <<'SUMS'
c79978692bc5c24bcbfa07032fa4ba75de3846b6cd86ee630673158671312b69  fluid/config.json
a895beec91f927837e48e1db8824dc1d226a29847e053cbf1f85118919a15559  fluid/fluid_speech_mlx.py
2a09ae3033356b3acd9b782da5183f80609806169e10629dcc38bca766a98ca7  fluid/model.8bit.safetensors
aabd64a2da736a1a1c21237c896b71628f6dd7364f1f5ec8a77f5e04b3ef1011  granite/config.json
ad32e8b87734e621ede4a52e64072a90b42b1599973a7c008efc1268541ea034  granite/generation_config.json
5b569c3744c42a9172ac976881539926b66176d03fbaaa3c51b5d2960067f6fc  granite/model.safetensors
3d7c14d3ed7a5218b2fd6797eaa5b3aa615c681938bd1734a510d7a6f8c1b9fb  granite/processor_config.json
a1c3ca763ce0690faf0df3456365358547acfdf766122c9e4a69be8e8708042e  granite/tokenizer.json
2f61ece3468bf7ca7a1b6dd3fd5b809814315bea9c298feea035fda4931b9f02  granite/tokenizer_config.json
88e64520b7532c838bddc4e16a988e802fe4f26fa010c33ed8e221c6f25eb576  qvac/decoder.int8.onnx
9c151ac1f44186614aa364ecaabe2f17c8a0990768b45e19c14d9927cb9f1b42  qvac/encoder.int8.onnx
caad1696d3048085b9d4fcd731204f7bd3fa9200b1d6c687629f4df266e39ada  qvac/joiner.int8.onnx
7950792005582ef269b6aeead5753899b6f87d40b006abdc7729141325fe9927  qvac/tokens.txt
SUMS
