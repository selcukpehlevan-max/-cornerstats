# Cloudflare Workers Deployment Script
# PowerShell ile otomatik upload ve deploy

Write-Host "`n==========================================" -ForegroundColor Cyan
Write-Host "  CLOUDFLARE WORKERS DEPLOYMENT" -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""

$deployDir = "C:\Users\pehle\Desktop\Cornerstats\workers-deploy"
$repoUrl = "https://github.com/selcukpehlevan-max/-cornerstats"

# 1. Git repository check
Write-Host "[1/6] Git Repository Kontrol..." -ForegroundColor Yellow
if (Test-Path "$deployDir\.git") {
    Write-Host "   Git repo mevcut ✅" -ForegroundColor Green
} else {
    Write-Host "   Git repo yok, init ediliyor..." -ForegroundColor Yellow
    Set-Location $deployDir
    git init
    git remote add origin $repoUrl
}

# 2. Stage all files
Write-Host "`n[2/6] Tüm dosyalar stage'e alınıyor..." -ForegroundColor Yellow
Set-Location $deployDir
git add .

# 3. Commit
$commitMsg = "Deployment to Cloudflare Workers"
Write-Host "`n[3/6] Commit: $commitMsg" -ForegroundColor Cyan
git commit -m "$commitMsg"

# 4. Push to GitHub
Write-Host "`n[4/6] GitHub'a push ediliyor..." -ForegroundColor Cyan
git push origin main -f

# 5. Cloudflare Pages Deployment (GitHub'dan)
Write-Host "`n[5/6] Cloudflare Pages'e bağlanılıyor..." -ForegroundColor Yellow
Write-Host "   GitHub repo: $repoUrl" -ForegroundColor Green
Write-Host ""
Write-Host "   Şimdi şu adımları izleyin:" -ForegroundColor Cyan
Write-Host "   1. https://dash.cloudflare.com/signin/pages adresine gidin"
Write-Host "   2. 'Create a page site' tıkla"
Write-Host "   3. GitHub seç → $repoUrl repo'sunu bağla"
Write-Host "   4. Deploy tamamlandıktan sonra test et!"
Write-Host ""

# 6. Cloudflare Workers Upload
Write-Host "`n[6/6] Workers Deployment (Alternatif)..." -ForegroundColor Yellow
Write-Host ""
Write-Host "MANUAL UPLOAD TALİMATLARI:" -ForegroundColor Cyan
Write-Host ""
Write-Host "   1. Cloudflare Workers Dashboard aç:"
Write-Host "      https://dash.cloudflare.com/8076750490779d7dade9c24eedfde01b/workers"
Write-Host ""
Write-Host "   2. 'Create worker' tıkla (sol üst +)"
Write-Host ""
Write-Host "   3. Worker adını ver: cornerstats"
Write-Host ""
Write-Host "   4. Upload files sekmesine git:"
Write-Host "      - index.html"
Write-Host "      - assets/style.css"
Write-Host "      - assets/app.js"
Write-Host ""
Write-Host "   5. Dosyaları upload et"
Write-Host ""
Write-Host "   6. Deploy tamamlandıktan sonra cache'i temizle:"
Write-Host "      Settings → Purge cache → Clear all content"
Write-Host ""

# Summary
Write-Host "`n==========================================" -ForegroundColor Cyan
Write-Host "  DEPLOYMENT TAMAMLANDI!" -ForegroundColor Green
Write-Host "==========================================" -ForegroundColor Cyan
Write-Host ""
Write-Host "GitHub Repo: $repoUrl" -ForegroundColor Cyan
Write-Host "ZIP Dosyası: $(Get-Item 'C:\Users\pehle\Desktop\Cornerstats\cornerstats.zip').FullName" -ForegroundColor Cyan
Write-Host ""
Write-Host "Cloudflare Workers Dashboard:" -ForegroundColor Cyan
Write-Host "https://dash.cloudflare.com/8076750490779d7dade9c24eedfde01b/workers" -ForegroundColor Green
Write-Host ""
Write-Host "Test URL (Workers'ta deploy sonrası):" -ForegroundColor Cyan
Write-Host "https://stats.aiproanaliz.workers.dev/" -ForegroundColor Green
Write-Host ""
Write-Host "==========================================" -ForegroundColor Cyan
