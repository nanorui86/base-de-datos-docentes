# Exporta LISTA PROF ACTUALIZAR a docentes.json. Nunca abre el .mdb original:
# trabaja sobre una copia temporal.
param(
    [Parameter(Mandatory)][string]$Mdb,
    [string]$Salida = "docentes.json",
    [string]$Tabla = "LISTA PROF ACTUALIZAR"
)
$ErrorActionPreference = "Stop"
$copia = Join-Path $env:TEMP "copia_docentes.mdb"
Copy-Item -LiteralPath $Mdb -Destination $copia -Force
$cn = New-Object -ComObject ADODB.Connection
$cn.Open("Provider=Microsoft.ACE.OLEDB.12.0;Data Source=$copia;Mode=Read")
$rs = $cn.Execute("SELECT * FROM [$Tabla]")
$filas = @()
while (-not $rs.EOF) {
    $fila = [ordered]@{}
    foreach ($c in $rs.Fields) { $fila[$c.Name] = if ($c.Value -is [DBNull]) { $null } else { $c.Value } }
    $filas += [pscustomobject]$fila
    $rs.MoveNext()
}
$cn.Close()
Remove-Item -LiteralPath $copia -Force
$filas | ConvertTo-Json -Depth 3 | Set-Content -Encoding UTF8 -LiteralPath $Salida
"Exportadas $($filas.Count) filas a $Salida"
