# Render every slide of the deck to PNG with PowerPoint (for checking the layout).
#   powershell -ExecutionPolicy Bypass -File tools\deck\render.ps1 [-Out folder]
param(
    [string]$Deck = (Join-Path $PSScriptRoot "..\..\docs\presentation\NER-Control-Tower.pptx"),
    [string]$Out = (Join-Path $PSScriptRoot "render")
)
$Deck = (Resolve-Path $Deck).Path
New-Item -ItemType Directory -Force $Out | Out-Null
Get-ChildItem $Out -Filter "slide-*.png" | Remove-Item
$app = New-Object -ComObject PowerPoint.Application
try {
    $pres = $app.Presentations.Open($Deck, $true, $false, $false)  # read-only, untitled, no window
    foreach ($slide in $pres.Slides) {
        $file = Join-Path $Out ("slide-{0:D2}.png" -f $slide.SlideIndex)
        $slide.Export($file, "PNG", 1600, 900)
    }
    $pres.Close()
    Write-Output "Rendered $((Get-ChildItem $Out -Filter 'slide-*.png').Count) slides to $Out"
} finally {
    $app.Quit()
    [System.Runtime.InteropServices.Marshal]::ReleaseComObject($app) | Out-Null
}
