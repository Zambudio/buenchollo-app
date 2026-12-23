# Lee el portapapeles, o borra de el y de su historial (Windows + V) solo lo copiado de la pagina.
# Todo entra y sale en base64: lo copiado nunca va en los argumentos.
#   leer    -> el texto
#   borrar  -> "borrado" o "fallo", y si puede estar en la nube: "si", "no" o "desconocida"
param([string]$Accion)
$ErrorActionPreference = 'Stop'
$utf8 = [Text.Encoding]::UTF8

if ($Accion -eq 'leer') {
    [Convert]::ToBase64String($utf8.GetBytes([string](Get-Clipboard -Raw)))
    exit
}

function Get-Plain([string]$Text) { $Text.Replace("`r`n", "`n").Trim() }

function Wait-Operation($Operation, [type]$Type) {
    $method = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
        $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
        $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
    } | Select-Object -First 1
    $task = $method.MakeGenericMethod($Type).Invoke($null, @($Operation))
    if (-not $task.Wait(5000)) { throw 'sin respuesta' }
    $task.Result
}

function Get-Copied([string]$Wanted) {
    $result = Wait-Operation ($clipboard::GetHistoryItemsAsync()) ([Windows.ApplicationModel.DataTransfer.ClipboardHistoryItemsResult])
    if ($result.Status -ne 'Success') { throw 'historial no disponible' }
    foreach ($item in $result.Items) {
        if ($item.Content.Contains('Text')) {
            if ((Get-Plain (Wait-Operation ($item.Content.GetTextAsync()) ([string]))) -eq $Wanted) { $item }
        }
    }
}

$resultado = 'fallo'
$nube = 'desconocida'
try {
    $copied = Get-Plain ($utf8.GetString([Convert]::FromBase64String([Console]::In.ReadToEnd().Trim())))
    Add-Type -AssemblyName System.Windows.Forms, System.Runtime.WindowsRuntime
    if ((Get-Plain ([string](Get-Clipboard -Raw))) -eq $copied) { [System.Windows.Forms.Clipboard]::Clear() }
    $clipboard = [Windows.ApplicationModel.DataTransfer.Clipboard, Windows.ApplicationModel.DataTransfer, ContentType=WindowsRuntime]
    if ($clipboard::IsRoamingEnabled()) { $nube = 'si' } else { $nube = 'no' }
    $left = 0
    if ($clipboard::IsHistoryEnabled()) {
        foreach ($item in @(Get-Copied $copied)) { $null = $clipboard::DeleteItemFromHistory($item) }
        # Solo vale si al volver a mirar ya no esta.
        foreach ($attempt in 1..5) {
            $left = @(Get-Copied $copied).Count
            if (-not $left) { break }
            Start-Sleep -Milliseconds 300
        }
    }
    if (-not $left -and (Get-Plain ([string](Get-Clipboard -Raw))) -ne $copied) { $resultado = 'borrado' }
} catch { }
"$resultado $nube"
