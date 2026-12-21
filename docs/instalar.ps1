# ClimaTempoal - instalador de un solo comando (Windows PowerShell)
#
#   irm https://nanarro.github.io/ClimaTempoal/instalar.ps1 | iex
#
# No pide permisos de administrador: todo queda en tu carpeta personal.
# Opcion avanzada: $env:CLIMATEMPOAL_URL cambia de donde se baja la app.
$ErrorActionPreference = "Stop"

$Url = $env:CLIMATEMPOAL_URL
if (-not $Url) { $Url = "https://nanarro.github.io/ClimaTempoal/climatempoal.py" }
$Carpeta = Join-Path $env:LOCALAPPDATA "ClimaTempoal"
$App = Join-Path $Carpeta "climatempoal.py"
$Lanzador = Join-Path $Carpeta "climatempoal.cmd"

Write-Host "Instalando ClimaTempoal en tu terminal..."

# 1) Python: buscar python o el lanzador py.
function Buscar-Python {
    $p = Get-Command python -ErrorAction SilentlyContinue
    if ($p) { return "python" }
    $p = Get-Command py -ErrorAction SilentlyContinue
    if ($p) { return "py" }
    return $null
}
$Python = Buscar-Python
if (-not $Python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Host "Falta Python; lo instalo con winget..."
        winget install --id Python.Python.3.12 --source winget --accept-source-agreements --accept-package-agreements
        # winget deja Python en el PATH nuevo; refrescar el de esta ventana.
        $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" +
                    [Environment]::GetEnvironmentVariable("Path", "User")
        $Python = Buscar-Python
    }
    if (-not $Python) {
        Write-Host "Falta Python 3. Instalalo desde https://www.python.org/downloads/ (marca 'Add python.exe to PATH') y vuelve a correr este comando."
        return
    }
}

# 2) Bajar la app.
New-Item -ItemType Directory -Force -Path $Carpeta | Out-Null
Invoke-WebRequest -Uri $Url -OutFile $App -UseBasicParsing
if (-not (Select-String -Path $App -Pattern "ClimaTempoal" -Quiet)) {
    Remove-Item $App -ErrorAction SilentlyContinue
    Write-Host "Lo que se bajo no parece ClimaTempoal; no instale nada."
    return
}

# 3) Lanzador .cmd: asi escribes 'climatempoal' a secas.
# PYTHONUTF8=1 hace que los iconos y acentos salgan bien en la consola.
$Contenido = "@echo off`r`nset PYTHONUTF8=1`r`n$Python `"%~dp0climatempoal.py`" %*`r`n"
Set-Content -Path $Lanzador -Value $Contenido -Encoding ASCII

# 4) PATH de usuario, sin duplicar.
$PathUsuario = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $PathUsuario) { $PathUsuario = "" }
$Partes = $PathUsuario.Split(";") | Where-Object { $_ -ne "" }
if ($Partes -notcontains $Carpeta) {
    $Nuevo = ($Partes + $Carpeta) -join ";"
    [Environment]::SetEnvironmentVariable("Path", $Nuevo, "User")
    Write-Host "Anadi ClimaTempoal a tu PATH (una sola vez)."
}
if (($env:Path.Split(";")) -notcontains $Carpeta) {
    $env:Path = $env:Path + ";" + $Carpeta
}

# 5) Verificacion final.
$Version = & $Lanzador --version
if ($LASTEXITCODE -eq 0) {
    Write-Host "Listo: $Version quedo instalado."
    Write-Host "Usalo escribiendo: climatempoal"
    Write-Host "Si en otra ventana no lo encuentra, cierrala y abre una nueva."
} else {
    Write-Host "Algo fallo al verificar la instalacion."
}
