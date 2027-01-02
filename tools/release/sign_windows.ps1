# 桌面端 Authenticode 代码签名（自签名预览证书；仅 Windows；在 Git Bash 里用 pwsh.exe 跑）
#
# 用法（仓库根）：
#   pwsh.exe -NoProfile -ExecutionPolicy Bypass -File tools/release/sign_windows.ps1
#   pwsh.exe -NoProfile -ExecutionPolicy Bypass -File tools/release/sign_windows.ps1 -Exe target/release/q1-desktop.exe
#
# 证书策略：
# - 优先复用当前用户证书存储（Cert:\CurrentUser\My）里 Subject 匹配、带私钥、未过期的代码签名证书；
# - 不存在时创建自签名代码签名证书（RSA 3072 / SHA-256 / EKU Code Signing / 3 年）；
# - 私钥只留在本机用户证书存储，**不导出、不入库、不进日志**；
# - 只导出公钥证书 .cer 供用户核对/手动导入受信任根（默认 tools/release/q1-preview-codesign.cer，可入库）。
#
# 说明：自签名证书不是公共受信任 CA 签发，资源管理器/SmartScreen 仍可能提示未知发布者；
# 用户把 .cer 导入「受信任的根证书颁发机构」（当前用户）后，本机 `Get-AuthenticodeSignature`
# 才会显示 Valid。正式发布可改用受信任 CA 的代码签名证书（把 .pfx 导入当前用户 My 存储并用
# -Subject 指定其主题即可；不要提交 .pfx 或口令）。
param(
    [string]$Exe = "target\\release\\q1-desktop.exe",
    [string]$CerOut = "tools\\release\\q1-preview-codesign.cer",
    [string]$Subject = "CN=Q1 Preview Code Signing (Paimon Adventure Notes), O=Teyvat Sparkle"
)
$ErrorActionPreference = 'Stop'
$exePath = (Resolve-Path -LiteralPath $Exe).Path
Write-Output "exe: $exePath"
$cert = Get-ChildItem Cert:\CurrentUser\My |
    Where-Object { $_.Subject -eq $Subject -and $_.HasPrivateKey -and $_.NotAfter -gt (Get-Date).AddDays(7) } |
    Sort-Object NotAfter -Descending | Select-Object -First 1
if (-not $cert) {
    $cert = New-SelfSignedCertificate -Type CodeSigningCert -Subject $Subject -KeyAlgorithm RSA -KeyLength 3072 `
        -HashAlgorithm SHA256 -KeyUsage DigitalSignature -NotAfter (Get-Date).AddYears(3) `
        -CertStoreLocation Cert:\CurrentUser\My
    Write-Output "cert: created new self-signed code signing certificate in Cert:\CurrentUser\My"
} else {
    Write-Output "cert: reusing certificate in Cert:\CurrentUser\My"
}
Write-Output ("cert: subject=" + $cert.Subject)
Write-Output ("cert: thumbprint=" + $cert.Thumbprint)
Write-Output ("cert: not_after=" + $cert.NotAfter.ToString("yyyy-MM-ddTHH:mm:ssZ"))
# 只导出公钥证书（.cer 不含私钥）。
Export-Certificate -Cert $cert -FilePath $CerOut -Type CERT | Out-Null
Write-Output "cer: $((Resolve-Path -LiteralPath $CerOut).Path)"
$sig = Set-AuthenticodeSignature -FilePath $exePath -Certificate $cert -HashAlgorithm SHA256
Write-Output ("sign: status=" + $sig.Status)
$v = Get-AuthenticodeSignature -FilePath $exePath
Write-Output ("verify: status=" + $v.Status)
Write-Output ("verify: sigtype=" + $v.SignatureType + " hash=" + $v.HashAlgorithm)
Write-Output ("verify: signer=" + $v.SignerCertificate.Subject)
Write-Output ("verify: thumbprint=" + $v.SignerCertificate.Thumbprint)
Write-Output ("verify: message=" + $v.StatusMessage)
if (-not $v.SignerCertificate -or $v.SignerCertificate.Thumbprint -ne $cert.Thumbprint) {
    Write-Output "SIGN_FAILED"
    exit 1
}
Write-Output "SIGN_OK"
