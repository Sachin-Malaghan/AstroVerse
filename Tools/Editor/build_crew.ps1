# Builds the crew (four people, two pressure suits) on this machine, about 6 minutes. See CLAUDE.md "Crew".
#   powershell -ExecutionPolicy Bypass -File Tools\Editor\build_crew.ps1
# Needs Unreal 5.8 with its MetaHuman plugins (part of the engine install) and Blender 4.5 or newer.
# The faces come from the engine's MetaHuman geometry, so the result (Content\Crew) is never committed.
param(
    [string]$Engine = "C:\Program Files\Epic Games\UE_5.8\Engine",
    [string]$Blender = ((Get-ChildItem "C:\Program Files\Blender Foundation\Blender *\blender.exe" -ErrorAction SilentlyContinue | Sort-Object FullName | Select-Object -Last 1).FullName)
)
$Repo = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Editor = "$Engine\Binaries\Win64\UnrealEditor-Cmd.exe"
$Project = "$Repo\AstroVerse.uproject"
$Out = "$Repo\Saved\Crew\Out"
if (-not $Blender) { Write-Host "Blender was not found (blender.org)."; exit 1 }
New-Item -ItemType Directory -Force $Out | Out-Null

Write-Host "1/4  A neutral person from MetaHuman Creator"
Start-Process $Editor -Wait -NoNewWindow -RedirectStandardOutput "$Repo\Saved\Crew\1.log" -ArgumentList "`"$Project`"", "-ExecutePythonScript=`"$Repo\Tools\Editor\make_crew_people.py`"", "-EnablePlugins=MetaHumanCharacter", "-RenderOffscreen", "-unattended", "-nosplash", "-nosound"
if (-not (Test-Path "$Repo\Saved\Crew\Body.fbx")) { Write-Host "No body was exported: see Saved\Crew\1.log"; exit 1 }

function Invoke-Blender([string[]]$Jobs) {
    $running = foreach ($j in $Jobs) {
        $script, $arg = $j -split " "
        Start-Process $Blender -PassThru -NoNewWindow -RedirectStandardOutput "$Repo\Saved\Crew\$arg.log" -ArgumentList "-b", "--python", "`"$Repo\Tools\Editor\$script`"", "--", $arg
    }
    $running | Wait-Process
}
Write-Host "2/4  Four faces"
Invoke-Blender @("build_crew_heads.py Commander", "build_crew_heads.py Pilot", "build_crew_heads.py Engineer", "build_crew_heads.py Scientist")
Write-Host "3/4  Two suits (cloth simulation)"
Invoke-Blender @("build_crew_suits.py launch", "build_crew_suits.py eva")
foreach ($f in "Commander", "Pilot", "Engineer", "Scientist", "Suit_Launch", "Suit_Eva") {
    if (-not (Test-Path "$Out\$f.glb")) { Write-Host "$f was not built: see the logs in Saved\Crew"; exit 1 }
}
Write-Host "4/4  Importing into Unreal"
$env:ASTRO_SETUP = "crew"
Start-Process $Editor -Wait -NoNewWindow -RedirectStandardOutput "$Repo\Saved\Crew\4.log" -ArgumentList "`"$Project`"", "-run=pythonscript", "-script=`"$Repo\Tools\Editor\setup_content.py`"", "-unattended", "-nosplash"
Remove-Item Env:ASTRO_SETUP
if (Test-Path "$Repo\Content\Crew\Suit_Eva\SK_Suit_Eva.uasset") { Write-Host "Done: the crew is in Content\Crew" } else { Write-Host "Import failed: see Saved\Crew\4.log"; exit 1 }
