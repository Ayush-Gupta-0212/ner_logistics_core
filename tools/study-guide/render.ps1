# Render the study guide to PDF with Word, then to page images (for checking the layout).
#   powershell -ExecutionPolicy Bypass -File tools\study-guide\render.ps1
$ErrorActionPreference = "Stop"
$root = [string](Resolve-Path (Join-Path $PSScriptRoot "..\.."))
[string]$doc = "$root\docs\presentation\NER-Backend-Study-Guide.docx"
[string]$out = "$root\tools\study-guide\render"
[string]$pdf = "$out\guide.pdf"
New-Item -ItemType Directory -Force $out | Out-Null
Remove-Item "$out\page-*.png", $pdf -ErrorAction SilentlyContinue

Write-Host "starting Word"
$word = New-Object -ComObject Word.Application
$word.DisplayAlerts = 0  # wdAlertsNone: never wait on a hidden dialog
try {
    $d = $word.Documents.Open($doc, $false, $true, $false)
    Write-Host "opened: $($d.ComputeStatistics(2)) pages"
    $d.ExportAsFixedFormat($pdf, 17)  # wdExportFormatPDF
    Write-Host "exported $pdf"
    $d.Close($false)
} finally {
    $word.Quit()
}

$py = "$root\backend\.venv\Scripts\python.exe"
& $py -c "import pymupdf, sys; d = pymupdf.open(sys.argv[1]); [p.get_pixmap(dpi=80).save(sys.argv[2] + f'/page-{i + 1:02d}.png') for i, p in enumerate(d)]; print(f'{len(d)} page images')" $pdf $out
