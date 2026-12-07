param([Parameter(Mandatory=$true)][string]$Root, [string]$Out = 'D:\ATCO\Product05_circuit_inventory.csv')
$ErrorActionPreference = 'Stop'
$rows = foreach ($c in Get-ChildItem -LiteralPath $Root -Directory) {
    $p = Join-Path $c.FullName '05_minimum_coverage_polygon'
    if (!(Test-Path -LiteralPath $p -PathType Container)) { continue }
    foreach ($v in Get-ChildItem -LiteralPath $p -Directory) {
        foreach ($l in Get-ChildItem -LiteralPath $v.FullName -Recurse -File -Filter '*_Lines.shp') {
            $n = $l.Name.Substring(0, $l.Name.Length - 10)
            [PSCustomObject]@{
                circuit_folder = $c.Name
                circuit_name = $n
                version = $v.Name
                coverage_path = $v.FullName
                lines = $l.FullName
                polygon_present = Test-Path -LiteralPath (Join-Path $l.DirectoryName ($n + '_Polygon.shp'))
                structures_present = Test-Path -LiteralPath (Join-Path $l.DirectoryName ($n + '_Structure_Locations.csv'))
            }
        }
    }
}
$rows | Export-Csv -LiteralPath $Out -NoTypeInformation -Encoding UTF8
Write-Host "Inventory: $Out"
