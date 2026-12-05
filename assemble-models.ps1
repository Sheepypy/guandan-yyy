# 从分片恢复模型文件，并校验 SHA-256
$ErrorActionPreference = "Stop"
function Join-Parts($dir, $prefix, $dest, $sha) {
    $parts = Get-ChildItem -Path $dir -Filter "$prefix.*" | Sort-Object Name
    if (-not $parts) { throw "缺少分片：$dir\$prefix.*" }
    $out = [System.IO.File]::Create($dest)
    try { foreach ($p in $parts) { $in = [System.IO.File]::OpenRead($p.FullName); $in.CopyTo($out); $in.Close() } }
    finally { $out.Close() }
    $actual = (Get-FileHash -Algorithm SHA256 $dest).Hash.ToLower()
    if ($actual -ne $sha) { throw "校验失败：$dest`n期望 $sha`n实际 $actual" }
    Write-Host "OK $dest"
}
Join-Parts "guandan-nn\models\parts" "top10.part" "guandan-nn\models\top10_selector_v3_online.pt" "91356edfd46ccfd54d03d5ce8bf181d3b31326d5650897a5a3d0c29e1bcedb08"
Join-Parts "guandan-yolov8\artifacts\parts" "card_model.part" "guandan-yolov8\artifacts\card_model.onnx" "b09a8a82311b5233998b41e7f7a8c1aff7077c89efa00d8d2681daff96f4f7a5"
