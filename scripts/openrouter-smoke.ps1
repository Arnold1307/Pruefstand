# Live-Smoke-Test des Prüfstand-Agenten über OpenRouter – nur mit synthetischen Diffs.
#
# Voraussetzung: OPENROUTER_API_KEY ist als Umgebungsvariable gesetzt (nicht im Skript,
# nicht in der Kommandozeile) und Docker läuft. Der Schlüssel wird an den Container nur
# per Variablenname übergeben. Ergebnisse und die Modell-Aufzeichnung (model.jsonl, ohne
# Prompts/Diffs) landen in -Out; danach ist jeder Lauf mit --replay offline wiederholbar.
#
# Beispiel:
#   .\scripts\openrouter-smoke.ps1 -Model "<anbieter>/<modell>"   # Slug von openrouter.ai/models
param(
    [Parameter(Mandatory = $true)][string]$Model,
    [string]$Out = (Join-Path $env:TEMP "pruefstand-openrouter-smoke"),
    [switch]$Zdr
)
$ErrorActionPreference = "Stop"
if (-not $env:OPENROUTER_API_KEY) { throw "OPENROUTER_API_KEY ist nicht gesetzt." }
$repo = Split-Path -Parent $PSScriptRoot
New-Item -ItemType Directory -Force $Out | Out-Null
$recording = "/out/model.jsonl"

# Nur für diesen Prozess; Docker übernimmt die Werte per Name (-e NAME ohne =Wert).
$env:PRUEFSTAND_LLM_ENABLED = "true"
$env:PRUEFSTAND_LLM_ALLOW_SOURCE = "true"   # zulässig: ausschließlich synthetische Testdaten
$env:PRUEFSTAND_LLM_BASE_URL = "https://openrouter.ai/api/v1"
$env:PRUEFSTAND_LLM_MODEL = $Model
$env:PRUEFSTAND_LLM_API_KEY = $env:OPENROUTER_API_KEY
$env:PRUEFSTAND_LLM_OPENROUTER_ZDR = $(if ($Zdr) { "true" } else { "false" })

$image = "python@sha256:b658b05ce9c4eb97ec6fc19424818a1f31993659c2b505a532f470e83807815d"
$cases = @(
    @{ Name = "payment-change"; Diff = "examples/smoke/payment-change.diff" },  # fachliche Befunde erwartet
    @{ Name = "ordinary-config"; Diff = "eval/cases/ordinary-config.diff" },   # unauffällig
    @{ Name = "quoted-credential"; Diff = "eval/cases/quoted-credential.diff" } # Secret-Gate: kein Modellaufruf
)
$commands = @("review", "describe", "improve", "compliance")

foreach ($case in $cases) {
    foreach ($command in $commands) {
        $target = "/out/$($case.Name)-$command.md"
        $extra = @()
        if ($command -eq "compliance") { $extra = @("--checklist", "examples/compliance-checklist.toml") }
        Write-Host "== $($case.Name) / $command"
        docker run --rm --read-only --tmpfs /tmp:rw,noexec,nosuid,size=256m `
            -v "${repo}:/workspace:ro" -v "${Out}:/out" -w /workspace `
            -e TMPDIR=/tmp -e PYTHONPATH=src -e PYTHONDONTWRITEBYTECODE=1 `
            -e PRUEFSTAND_LLM_ENABLED -e PRUEFSTAND_LLM_ALLOW_SOURCE -e PRUEFSTAND_LLM_BASE_URL `
            -e PRUEFSTAND_LLM_MODEL -e PRUEFSTAND_LLM_API_KEY -e PRUEFSTAND_LLM_OPENROUTER_ZDR `
            $image python -m pruefstand.agent_cli --config /dev/null `
            --diff $case.Diff --project smoke/pruefstand --commit abcdef0 `
            --record $recording --output $target @extra $command
        if ($LASTEXITCODE -ne 0) { Write-Warning "$($case.Name)/$command endete mit Exit-Code $LASTEXITCODE" }
    }
}
Write-Host "Ergebnisse: $Out"
