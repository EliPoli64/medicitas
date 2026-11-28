# Windows: materializa los enlaces de skills (y CLAUDE.md/GEMINI.md -> AGENTS.md)
# sin admin ni Modo desarrollador.
# git sin core.symlinks deja los enlaces como archivos de texto; este script los
# cambia por junctions (carpetas) o hardlinks (archivos) hacia skills/.
# Es idempotente: se puede volver a correr tras un pull o checkout.
#   powershell -ExecutionPolicy Bypass -File scripts/link-skills.ps1
$ErrorActionPreference = 'Stop'
Set-Location (git rev-parse --show-toplevel)

git ls-files -s .claude/skills .opencode/skill CLAUDE.md GEMINI.md | ForEach-Object {
    $mode, $hash, $stage, $path = $_ -split '\s+', 4
    if ($mode -ne '120000') { return }

    $objetivo = (git cat-file -p $hash).Trim()
    $enlace = Join-Path $PWD $path
    $destino = [IO.Path]::GetFullPath((Join-Path (Split-Path $enlace) $objetivo))
    if (-not (Test-Path $destino)) { Write-Warning "falta $destino"; return }

    $actual = Get-Item $enlace -Force
    if ($actual.Attributes -band [IO.FileAttributes]::ReparsePoint) { return }
    # hardlink ya hecho: mismo contenido que el destino
    if (-not $actual.PSIsContainer -and (Test-Path $destino -PathType Leaf) -and
        ((Get-FileHash $enlace).Hash -eq (Get-FileHash $destino).Hash)) { return }
    if ($actual.PSIsContainer) { Write-Warning "$path es una carpeta real; no se toca"; return }

    Remove-Item $enlace
    if (Test-Path $destino -PathType Container) {
        New-Item -ItemType Junction -Path $enlace -Target $destino | Out-Null
    } else {
        New-Item -ItemType HardLink -Path $enlace -Target $destino | Out-Null
    }
    git update-index --skip-worktree $path
    Write-Host "enlazado $path"
}
