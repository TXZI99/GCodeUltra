DB = [
    [
        "mradermacher/Qwen2.5-Coder-7B-Instruct-abliterated-GGUF",
        "5fcbd793067483708b79fb9847677cd7120cca61",
        {
            "Qwen2.5-Coder-7B-Instruct-abliterated.Q4_K_M.gguf": [
                4683074560,
                "faa3bca10192d6186d8f0aed88232f28d1db3c0508444df8c79688de7e858458",
            ],
            "Qwen2.5-Coder-7B-Instruct-abliterated.Q6_K.gguf": [
                6254199808,
                "da8df8b79c7832531e1625599ffe3c50b7cfc28d8006a3d44762b3c0610fcf01",
            ],
            "Qwen2.5-Coder-7B-Instruct-abliterated.Q8_0.gguf": [
                8098526208,
                "23b9d0a29f5723ba66d80fb134f27918fd01d88b3eab7aeab84dcf734fbd869c",
            ],
        },
    ],
    [
        "mradermacher/Qwen2.5-Coder-14B-Instruct-abliterated-GGUF",
        "6a5dcca31ef7dd0888c29fa5fe8591284853050a",
        {
            "Qwen2.5-Coder-14B-Instruct-abliterated.Q4_K_M.gguf": [
                8988111360,
                "7e12c8c19f45298841752f6205b23b276ec865b7891c0feda5f9fd86ba2c60b7",
            ],
            "Qwen2.5-Coder-14B-Instruct-abliterated.Q6_K.gguf": [
                12124684800,
                "b819f87df0b0bfcf6e485354820eafeedd5a1cff130b7d6b22be8f935e0a3c16",
            ],
            "Qwen2.5-Coder-14B-Instruct-abliterated.Q8_0.gguf": [
                15701598720,
                "ec580d72fada80cc60718e854383fa6587b87a89004ff92e14a8ce681ebfce1d",
            ],
        },
    ],
    [
        "mradermacher/Huihui-Qwen3-Coder-30B-A3B-Instruct-abliterated-GGUF",
        "d7da518983e85529d7e7de7c9ef3901bcf9d8f51",
        {
            "Huihui-Qwen3-Coder-30B-A3B-Instruct-abliterated.Q4_K_M.gguf": [
                18556689600,
                "78e46edeaa74d5557bcbb8a5da2d134fb448c4a5dcbee5ce12022484bde0705d",
            ],
            "Huihui-Qwen3-Coder-30B-A3B-Instruct-abliterated.Q6_K.gguf": [
                25092535488,
                "e003c747b938efe3239ccd1a49913f633313ea4a6c4498f83d6a3b35175ab4d8",
            ],
            "Huihui-Qwen3-Coder-30B-A3B-Instruct-abliterated.Q8_0.gguf": [
                32483935424,
                "4b27cd880e31c68f1b8382fa848abf579c2ef8963b985f40aa48f8315db3f8e9",
            ],
        },
    ],
    [
        "mradermacher/Huihui-Qwen3-Coder-Next-abliterated-GGUF",
        "865bbba20de1673f59815fd331d790900c75af9c",
        {
            "Huihui-Qwen3-Coder-Next-abliterated.Q4_K_M.gguf": [
                48487032960,
                "14607f1f49aa0e259e929e9f95a000f2d7bbcfb223d1e407c38d1af847f94a17",
            ],
            "Huihui-Qwen3-Coder-Next-abliterated.Q6_K.gguf": [
                65528467584,
                "91f2963967a3784838e4ea74f1589dcf73edf85ba254da636dfbbe7559e22cbf",
            ],
            "Huihui-Qwen3-Coder-Next-abliterated.Q8_0.gguf": [
                84812058752,
                "20f21b38818d114c9e8b8f30c1fba186d6e4d331326fc1621fd794beb3adf57a",
            ],
        },
    ],
    [
        "mradermacher/Qwen2.5-Coder-32B-Instruct-abliterated-GGUF",
        "02c7b3729ab92bed45b26b78275925fdcd80a4e2",
        {
            "Qwen2.5-Coder-32B-Instruct-abliterated.Q4_K_M.gguf": [
                19851336960,
                "24ff0b0c0282f10b7ec9060dca6b5d716d96d9829873fd3b048c1639cd4b87e3",
            ],
            "Qwen2.5-Coder-32B-Instruct-abliterated.Q6_K.gguf": [
                26886155520,
                "0d344f5190b5de1556367ef5bf1a64527e905f739acdeb034f0ccc1707f85c09",
            ],
            "Qwen2.5-Coder-32B-Instruct-abliterated.Q8_0.gguf": [
                34820885760,
                "1d1506238d10b2413bb8611a6741c0722c1b9af03f918d5dbdbd483d1f6fb867",
            ],
        },
    ],
]
BOOT = '#!/bin/bash\nset -Eeuo pipefail\nexport DEBIAN_FRONTEND=noninteractive\nmkdir -p /opt/g4\ncd /opt/g4\nexec >>/var/log/g4-setup.log 2>&1\nsay(){\n local msg="G4LOG $*"\n echo "$msg"\n for dev in /dev/ttyS0 /dev/console /dev/ttyS0 /dev/console; do\n   if printf \'%s\\n\' "$msg" >"$dev" 2>/dev/null; then return 0; fi\n   sleep 1\n done\n logger -t g4-start -- "$msg" || true\n return 0\n}\ntrap \'say "FAIL line $LINENO"; tail -c 900 /var/log/g4-setup.log >/dev/console || true\' ERR\nsay "Host $(cut -d\' \' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"\nif ! nvidia-smi -L; then\n attempt=$(cat driver-attempt 2>/dev/null || echo 0)\n if (( attempt >= 3 )); then\n   say "FAIL NVIDIA driver after 3 attempts"\n   exit 1\n fi\n echo "$((attempt+1))" >driver-attempt\n say "NVIDIA driver ($((attempt+1))/3)"\n curl -fsSL --retry 3 https://storage.googleapis.com/compute-gpu-installation-us/installer/latest/cuda_installer.pyz -o driver.pyz\n pending_reboot(){\n   [[ "$(systemctl is-system-running 2>/dev/null || true)" == stopping ]] ||\n   [[ -e /run/systemd/shutdown/scheduled ]] ||\n   grep -Eiq \'Rebooting now[.]|Executing: reboot now|already a shutdown or sleep operation in progress\' driver-last.log\n }\n rc=0\n python3 -u driver.pyz install_driver 2>&1 | tee driver-last.log || rc=$?\n if pending_reboot; then\n   say "NVIDIA: reboot in progress, waiting for next boot"\n   exit 0\n fi\n if (( rc != 0 )); then\n   say "FAIL NVIDIA installer exit $rc"\n   exit "$rc"\n fi\n if ! nvidia-smi -L; then\n   say "NVIDIA: requesting reboot"\n   if ! systemctl --no-block reboot >>driver-last.log 2>&1; then\n     if ! pending_reboot; then\n       tail -c 600 driver-last.log >/dev/console || true\n       say "FAIL NVIDIA reboot"\n       exit 1\n     fi\n   fi\n   exit 0\n fi\nfi\nsay "GPU $(nvidia-smi --query-gpu=name,memory.free --format=csv,noheader)"\nsay "Docker + CUDA"\ncurl -fsSL --retry 3 https://nvidia.github.io/libnvidia-container/gpgkey | gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container.gpg\necho \'deb [signed-by=/usr/share/keyrings/nvidia-container.gpg] https://nvidia.github.io/libnvidia-container/stable/deb/amd64 /\' >/etc/apt/sources.list.d/nvidia-container.list\napt-get -o Acquire::Retries=3 update\napt-get -o DPkg::Lock::Timeout=180 install -y docker.io nvidia-container-toolkit\nnvidia-ctk runtime configure --runtime=docker\nsystemctl restart docker\nimg=ghcr.io/ggml-org/llama.cpp@sha256:1112b4d784d5b91a23b3066477164141f6d6853a497aecd1b9668b2f5b5046d5\ndocker pull "$img"\nsay "GGUF download"\nmkdir -p models\ncurl -fsSL --retry 3 -C - -o models/model.gguf \'@URL@\'\nsay "SHA256"\necho \'@SHA@  models/model.gguf\' | sha256sum -c -\nsay "llama.cpp"\ndocker run --rm --gpus all --network host -v /opt/g4/models:/models:ro "$img" -m /models/model.gguf --alias @ALIAS@ -c @CTX@ -ngl @NGL@ --parallel 1 -fa on -ctk @KV@ -ctv @KV@ @SPEC@ --jinja --host 127.0.0.1 --port 18100 >server.log 2>&1 &\npid=$!\nfor i in $(seq 1 150); do\n if curl -fsS http://127.0.0.1:18100/health; then\n   say "READY"\n   wait "$pid"\n   exit\n fi\n if ! kill -0 "$pid"; then break; fi\n sleep 2\ndone\ntail -c 800 server.log >/dev/console || true\nsay "FAIL llama.cpp"\n'

VLLM_BOOT = '#!/bin/bash\nset -Eeuo pipefail\nexport DEBIAN_FRONTEND=noninteractive\nmkdir -p /opt/g4\ncd /opt/g4\nexec >>/var/log/g4-setup.log 2>&1\nsay(){\n local msg="G4LOG $*"\n echo "$msg"\n for dev in /dev/ttyS0 /dev/console; do\n   if printf \'%s\\n\' "$msg" >"$dev" 2>/dev/null; then return 0; fi\n   sleep 1\n done\n logger -t g4-start -- "$msg" || true\n return 0\n}\ntrap \'say "FAIL line $LINENO"; tail -c 900 /var/log/g4-setup.log >/dev/console || true\' ERR\nsay "Host $(cut -d\' \' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"\nif ! nvidia-smi -L; then\n curl -fsSL --retry 3 https://storage.googleapis.com/compute-gpu-installation-us/installer/latest/cuda_installer.pyz -o driver.pyz\n python3 -u driver.pyz install_driver || true\n systemctl --no-block reboot || true\n exit 0\nfi\nsay "GPU $(nvidia-smi --query-gpu=name,memory.free --format=csv,noheader)"\ncurl -fsSL --retry 3 https://nvidia.github.io/libnvidia-container/gpgkey | gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container.gpg\necho \'deb [signed-by=/usr/share/keyrings/nvidia-container.gpg] https://nvidia.github.io/libnvidia-container/stable/deb/amd64 /\' >/etc/apt/sources.list.d/nvidia-container.list\napt-get -o Acquire::Retries=3 update\napt-get -o DPkg::Lock::Timeout=180 install -y docker.io nvidia-container-toolkit\nnvidia-ctk runtime configure --runtime=docker\nsystemctl restart docker\nsay "vLLM"\ndocker run --rm --gpus all --network host -v /opt/g4/hf-cache:/root/.cache/huggingface vllm/vllm-openai:v0.7.3 --model \'@REPO@\' --revision \'@REV@\' --served-model-name @ALIAS@ --max-model-len @CTX@ --kv-cache-dtype @KV@ @QUANT@ @SPEC@ --host 127.0.0.1 --port 18100 >server.log 2>&1 &\npid=$!\nfor i in $(seq 1 240); do\n if curl -fsS http://127.0.0.1:18100/health; then\n   say "READY"\n   wait "$pid"\n   exit\n fi\n if ! kill -0 "$pid"; then break; fi\n sleep 3\ndone\ntail -c 800 server.log >/dev/console || true\nsay "FAIL vLLM"\n'

EXL3_BOOT = '#!/bin/bash\nset -Eeuo pipefail\nexport DEBIAN_FRONTEND=noninteractive\nmkdir -p /opt/g4\ncd /opt/g4\nexec >>/var/log/g4-setup.log 2>&1\nsay(){\n local msg="G4LOG $*"\n echo "$msg"\n for dev in /dev/ttyS0 /dev/console; do\n   if printf \'%s\\n\' "$msg" >"$dev" 2>/dev/null; then return 0; fi\n   sleep 1\n done\n logger -t g4-start -- "$msg" || true\n return 0\n}\ntrap \'say "FAIL line $LINENO"; tail -c 900 /var/log/g4-setup.log >/dev/console || true\' ERR\nsay "Host $(cut -d\' \' -f1,2 /etc/ssh/ssh_host_ed25519_key.pub)"\nif ! nvidia-smi -L; then\n curl -fsSL --retry 3 https://storage.googleapis.com/compute-gpu-installation-us/installer/latest/cuda_installer.pyz -o driver.pyz\n python3 -u driver.pyz install_driver || true\n systemctl --no-block reboot || true\n exit 0\nfi\nsay "GPU $(nvidia-smi --query-gpu=name,memory.free --format=csv,noheader)"\ncurl -fsSL --retry 3 https://nvidia.github.io/libnvidia-container/gpgkey | gpg --batch --yes --dearmor -o /usr/share/keyrings/nvidia-container.gpg\necho \'deb [signed-by=/usr/share/keyrings/nvidia-container.gpg] https://nvidia.github.io/libnvidia-container/stable/deb/amd64 /\' >/etc/apt/sources.list.d/nvidia-container.list\napt-get -o Acquire::Retries=3 update\napt-get -o DPkg::Lock::Timeout=180 install -y docker.io nvidia-container-toolkit python3-pip\nnvidia-ctk runtime configure --runtime=docker\nsystemctl restart docker\nsay "ExLlamaV3"\npython3 -m pip install --no-cache-dir huggingface_hub exllamav3\nmkdir -p /opt/g4/models/exl3\npython3 -c "from huggingface_hub import snapshot_download; snapshot_download(\'@REPO@\', revision=\'@REV@\', local_dir=\'/opt/g4/models/exl3\')"\npython3 -m exllamav3.server --model /opt/g4/models/exl3 --model-name @ALIAS@ --max-seq-len @CTX@ --cache-mode @KV@ --host 127.0.0.1 --port 18100 >server.log 2>&1 &\npid=$!\nfor i in $(seq 1 200); do\n if curl -fsS http://127.0.0.1:18100/v1/models; then\n   say "READY"\n   wait "$pid"\n   exit\n fi\n if ! kill -0 "$pid"; then break; fi\n sleep 3\ndone\ntail -c 800 server.log >/dev/console || true\nsay "FAIL ExLlamaV3"\n'
profiles = {
    12: [(0, "Q6_K", 16384), (0, "Q8_0", 8192), (1, "Q4_K_M", 4096)],
    24: [(2, "Q4_K_M", 16384), (1, "Q8_0", 16384), (4, "Q4_K_M", 8192)],
    48: [(2, "Q6_K", 32768), (2, "Q8_0", 32768), (4, "Q8_0", 16384)],
    96: [(3, "Q6_K", 32768), (3, "Q8_0", 16384), (2, "Q8_0", 65536)],
}
