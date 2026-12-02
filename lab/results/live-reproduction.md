# Tái hiện bonus live B3 trên Windows

Live đã chạy thật bằng Qwen2.5-0.5B-Instruct Q4_K_M trên CPU qua llama.cpp, provider `custom` được helper của đề hỗ trợ. Không cần tài khoản cloud/API key trả phí. Core vẫn chạy bằng `.venv` offline; SDK live nằm riêng trong `state/live-env`. Binaries/model/cache không được commit.

Nguồn chính thức: [llama.cpp server](https://github.com/ggml-org/llama.cpp/tree/master/tools/server), [model Qwen](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF). Phiên bản, URL pin revision, SHA-256, SDK và tham số thực tế nằm trong [live-runtime.json](live-runtime.json); dependency đầy đủ trong [live-env-freeze.txt](live-env-freeze.txt).

## Chuẩn bị từ root repo

```powershell
python -m venv state/live-env
state/live-env/Scripts/python.exe -m pip install -r lab/config/requirements.txt langchain-openai==1.8.5
$runtime = Get-Content -Raw lab/results/live-runtime.json | ConvertFrom-Json
$assetRoot = Join-Path (Get-Location) 'state/local-llm'
New-Item -ItemType Directory -Force $assetRoot | Out-Null
$archive = Join-Path $assetRoot 'llama-b12921-bin-win-cpu-x64.zip'
$model = Join-Path $assetRoot 'qwen2.5-0.5b-instruct-q4_k_m.gguf'
Invoke-WebRequest -Uri $runtime.server_archive_url -OutFile $archive
Invoke-WebRequest -Uri $runtime.model_url -OutFile $model
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $archive).Hash.ToLowerInvariant() -ne $runtime.server_archive_sha256) {
    throw 'Server archive hash mismatch'
}
if ((Get-FileHash -Algorithm SHA256 -LiteralPath $model).Hash.ToLowerInvariant() -ne $runtime.model_sha256) {
    throw 'Model hash mismatch'
}
$binaryRoot = Join-Path $assetRoot $runtime.server_release
Expand-Archive -LiteralPath $archive -DestinationPath $binaryRoot -Force
$server = (Get-ChildItem -LiteralPath $binaryRoot -Filter llama-server.exe -Recurse | Select-Object -First 1).FullName
```

Để tái hiện đúng môi trường đã chạy, có thể cài `-r lab/results/live-env-freeze.txt` trong live-env mới thay cho việc resolve SDK lại. Mạng dùng để tải package/model; inference chỉ dùng loopback.

## Khởi động, chạy và dừng

```powershell
$env:PYTHONUTF8 = '1'
$env:LAB_FORCE_OFFLINE = '0'
$env:LLM_PROVIDER = 'custom'
$env:LLM_MODEL = 'memory-lab-qwen'
$env:LLM_TEMPERATURE = '0'
$env:CUSTOM_BASE_URL = 'http://127.0.0.1:18081/v1'
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:TEMP = Join-Path (Get-Location) 'state/tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$modelArgs = @('-m', ('"' + $model + '"'), '--host', '127.0.0.1', '--port', '18081',
               '-c', '4096', '-np', '1', '-t', '4', '-n', '160', '--alias', 'memory-lab-qwen')
$localProcess = Start-Process -FilePath $server -ArgumentList $modelArgs -WindowStyle Hidden `
    -RedirectStandardOutput (Join-Path $assetRoot 'server.stdout.txt') `
    -RedirectStandardError (Join-Path $assetRoot 'server.stderr.txt') -PassThru
try {
    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            Invoke-RestMethod 'http://127.0.0.1:18081/health' -TimeoutSec 2 | Out-Null
            $ready = $true
            break
        } catch { Start-Sleep -Seconds 1 }
    }
    if (-not $ready) { throw 'Local server did not become ready' }
    state/live-env/Scripts/python.exe -u lab/src/benchmark.py --live --output state/live-rerun.json
    if ($LASTEXITCODE -ne 0) { throw 'Live benchmark failed' }
} finally {
    Stop-Process -Id $localProcess.Id -ErrorAction SilentlyContinue
    $env:LAB_FORCE_OFFLINE = '1'
}
```

Ví dụ dùng output trong `state/` để không ghi đè log đã nộp. `--live` chỉ chạy khi config live được bật tường minh; không thay LLM lỗi bằng câu trả lời offline. Output rỗng từ provider gây lỗi. Server bind `127.0.0.1`, được dừng sau kiểm chứng; không bật dịch vụ public hay gửi dữ liệu cá nhân thật.

## Phạm vi và kết quả

Suite riêng gồm 4 lượt training và 2 recall/thread mới, mỗi agent ở offline/live; 12 lần gọi LLM thật. Ngưỡng demo 180 token, giữ 2 message; hai benchmark bắt buộc vẫn giữ cấu hình mặc định và dữ liệu nguyên bản.

| Chế độ | Recall | Quality | Token prompt ước lượng | Input/output token endpoint | Thời gian các request |
|---|---:|---:|---:|---|---:|
| offline/Baseline | 0 | 0 | 416 | Không gọi provider | 0.0037 s |
| offline/Advanced | 1 | 5 | 610 | Không gọi provider | 0.0262 s |
| live/Baseline | 0 | 0 | 608 | 918 / 217 | 6.0633 s |
| live/Advanced | 1 | 5 | 1254 | 1417 / 140 | 6.1757 s |

[Trace cuối](live-benchmark.json) có từng input giả lập, response thật, thread, usage và thời gian. [Log dạng bảng](live-benchmark.txt) là stdout chạy thật. Thời gian chỉ cộng request, không gồm tải model/khởi động; có cache/prefill và không phải benchmark hiệu năng chuẩn. Ngữ cảnh, tokenizer, system text và response khác nhau nên cột ước lượng ký tự khác số token endpoint.

[Trace lần đầu](live-initial.json) và [log lần đầu](live-initial.txt) được giữ lại: Advanced chỉ đạt recall 0.5 vì model nhỏ hiểu câu nghề nghiệp thành hỏi về trợ lý. Chỉ dẫn hệ thống được sửa để đại từ mình/tôi chỉ người dùng; dữ liệu, câu hỏi và scoring giữ nguyên. Sau sửa, hai lần chạy cùng suite đều đạt recall 1.0. Trace cuối gắn với commit code trong live-runtime; trace đầu là lịch sử chẩn đoán trước sửa.

Phí hosted API của lần chạy local: **0 USD**. Điện, thời gian CPU, RAM, tải mạng và khấu hao máy **chưa quy đổi thành tiền**; không gọi tổng chi phí bằng 0. Nếu đổi sang cloud, cần tính input/output thực tế theo giá provider và bảo vệ dữ liệu/key. Model nhỏ vẫn có thể hiểu sai, sinh thông tin không có trong profile, hoặc nhầm fact cũ trong summary; kết quả hai câu demo không bảo đảm chất lượng mọi hội thoại. Chưa kiểm chứng các provider khác hoặc toàn bộ Standard/Stress bằng LLM live.
