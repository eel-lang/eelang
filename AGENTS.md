# AGENTS.md

## Установка плагина в PyCharm после фичи

После завершения любой фичи (особенно меняющей язык, компилятор, таблицы или код плагина) нужно собрать и установить плагин в локальный PyCharm, а не ограничиваться прохождением тестов.

Окружение на этой машине:

- `JAVA_HOME` для Gradle: `C:\Users\abetkin\.jdks\jbr-25.0.5.1` (JDK 25). В Git Bash перед вызовом `./gradlew` задайте `export JAVA_HOME='C:\Users\abetkin\.jdks\jbr-25.0.5.1'`.
- `pycharmHome` уже задан в `~/.gradle/gradle.properties` (`C:/Users/abetkin/Videos/PyCharm`) — передавать `-PpycharmHome` не обязательно.
- Плагин ставится в каталог `plugins` пользовательского профиля PyCharm: `%APPDATA%\JetBrains\PyCharm2026.3\plugins` (если плагин установлен и в другие IDE, например IntelliJ IDEA — проверьте `ls "$APPDATA"/JetBrains/*/plugins/eel-ide` и обновите их тоже).
- В IntelliJ Platform Gradle Plugin здесь **нет** задачи `installPlugin` — установка выполняется распаковкой zip из `build/distributions/` в каталог `plugins`.

Сначала соберите zip из корня репозитория:

```bash
cd pycharm-plugin
export JAVA_HOME='C:\Users\abetkin\.jdks\jbr-25.0.5.1'
./gradlew buildPlugin --console=plain
```

Если PyCharm закрыт (или только что закрыт пользователем), установка — распаковкой zip из корня репозитория:

```bash
python - <<'EOF'
import os, pathlib, zipfile
zip_path = sorted(pathlib.Path("pycharm-plugin/build/distributions").glob("eel-ide-*.zip"))[-1]
dest = pathlib.Path(os.environ["APPDATA"]) / "JetBrains" / "PyCharm2026.3" / "plugins"
with zipfile.ZipFile(zip_path) as z:
    z.extractall(dest)
print("Installed", zip_path.name, "into", dest)
EOF
```

Нюансы установки:

- При смене версии в `pycharm-plugin/gradle.properties` старый `eel-ide-<старая версия>.jar` в `plugins/eel-ide/lib/` перед распаковкой удали, чтобы в плагине не оказалось два jar.
- Изменения плагина подхватываются только после перезапуска PyCharm — в конце отчёта о фиче явно укажите, установлен ли плагин и требуется ли (или уже выполнен) перезапуск IDE.

### PyCharm запущен: установка через штатное окно с кнопкой «Restart PyCharm» (предпочтительно)

Если PyCharm запущен, Windows блокирует `eel-ide-*.jar` в `plugins`: открытие на запись (`"wb"` / `extractall`) падает с `PermissionError` (или `OSError EINVAL` на Python 3.7), а переименование заблокированного jar — с `WinError 5` / `PermissionError`. Принудительно PyCharm **не убивайте** — пользователь может потерять несохранённую работу.

Вместо распаковки в заблокированный каталог вызовите штатный установщик самой IDE через `Install Plugin from Disk` (Find Action `Ctrl+Shift+A`). PyCharm сам поставит zip в отложенную очередь обновления (он умеет обходить блокировку jar через перезапуск) и покажет пользователю своё окно/кнопку **Restart PyCharm**. Перезапуск пользователь нажимает сам — агент его не нажимает и процесс не перезапускает.

Интерфейс PyCharm на этой машине английский. Действие вызывается через UI Automation (`SendKeys` + буфер обмена; прежний текст буфера обязательно сохраняется и возвращается в `finally`). Перед вызовом предупредите пользователя, что окно PyCharm станет активным на несколько секунд и клавиши трогать не нужно.

Сохраните скрипт во временный файл (например `/tmp/install_eel_plugin.ps1`) и запустите из Git Bash: `powershell -NoProfile -ExecutionPolicy Bypass -File "$(cygpath -w /tmp/install_eel_plugin.ps1)"`. После выполнения удалите временный `.ps1`.

```powershell
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
Add-Type @"
using System;
using System.Text;
using System.Runtime.InteropServices;
public class Win32 {
    [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr hWnd);
    [DllImport("user32.dll")] public static extern uint GetWindowThreadProcessId(IntPtr hWnd, out uint lpdwProcessId);
    [DllImport("user32.dll")] public static extern bool GetClassName(IntPtr hWnd, StringBuilder lpClassName, int nMaxCount);
    [DllImport("user32.dll")] public static extern bool EnumWindows(EnumWindowsProc enumProc, IntPtr lParam);
    public delegate bool EnumWindowsProc(IntPtr hWnd, IntPtr lParam);
    [DllImport("user32.dll")] public static extern bool IsWindowVisible(IntPtr hWnd);
    [DllImport("user32.dll", CharSet=CharSet.Unicode)] public static extern int GetWindowTextW(IntPtr hWnd, StringBuilder lpString, int nMaxCount);
}
"@

$proc = Get-Process pycharm64 | Sort-Object StartTime -Descending | Select-Object -First 1
$pycharmPid = $proc.Id
$main = $proc.MainWindowHandle
if ([Win32]::IsIconic($main)) { [Win32]::ShowWindow($main, 9) | Out-Null }
[Win32]::SetForegroundWindow($main) | Out-Null
Start-Sleep -Milliseconds 800

$oldClip = $null
try { $oldClip = Get-Clipboard -Raw } catch {}

try {
    [System.Windows.Forms.SendKeys]::SendWait("^+a")
    Start-Sleep -Milliseconds 1200
    Set-Clipboard -Value "Install Plugin from Disk"
    [System.Windows.Forms.SendKeys]::SendWait("^v")
    Start-Sleep -Milliseconds 1800
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")

    $found = $false
    $script:dlg = [IntPtr]::Zero
    $deadline = (Get-Date).AddSeconds(8)
    while ((Get-Date) -lt $deadline) {
        Start-Sleep -Milliseconds 400
        $callback = [Win32+EnumWindowsProc]{
            param($hWnd, $lParam)
            $pidOut = [uint32]0
            [Win32]::GetWindowThreadProcessId($hWnd, [ref]$pidOut) | Out-Null
            if ($pidOut -eq $pycharmPid -and [Win32]::IsWindowVisible($hWnd)) {
                $cls = New-Object System.Text.StringBuilder 256
                [Win32]::GetClassName($hWnd, $cls, 256) | Out-Null
                $title = New-Object System.Text.StringBuilder 512
                [Win32]::GetWindowTextW($hWnd, $title, 512) | Out-Null
                if ($hWnd -ne $main -and ($cls.ToString() -eq "#32770" -or $title.ToString() -match "Install|Choose|Plugin")) {
                    $script:dlg = $hWnd
                    return $false
                }
            }
            return $true
        }
        [Win32]::EnumWindows($callback, [IntPtr]::Zero) | Out-Null
        if ($script:dlg -ne [IntPtr]::Zero) { $found = $true; break }
    }

    if (-not $found) {
        Write-Output "DIALOG_NOT_FOUND: окно выбора файла не найдено — проверьте окно PyCharm вручную"
        exit 2
    }

    [Win32]::SetForegroundWindow($script:dlg) | Out-Null
    Start-Sleep -Milliseconds 500
    [System.Windows.Forms.SendKeys]::SendWait("%n")   # Alt+N — фокус в поле "File name"
    Start-Sleep -Milliseconds 300
    $distDir = "C:\Users\abetkin\Saved Games\eelang\pycharm-plugin\build\distributions"
    $zipPath = (Get-ChildItem $distDir -Filter "eel-ide-*.zip" | Sort-Object LastWriteTime | Select-Object -Last 1).FullName
    Set-Clipboard -Value $zipPath
    [System.Windows.Forms.SendKeys]::SendWait("^v")
    Start-Sleep -Milliseconds 400
    [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
    Start-Sleep -Seconds 3
    Write-Output "Zip передан в PyCharm ($zipPath); ожидайте кнопки Restart PyCharm"
} finally {
    if ($null -ne $oldClip) { Set-Clipboard -Value $oldClip }
}
```

После того как пользователь нажал перезапуск, проверьте установку, а не кэш очереди:

- сравните SHA-256 установленного `%APPDATA%\JetBrains\PyCharm2026.3\plugins\eel-ide\lib\eel-ide-<версия>.jar` с jar из `pycharm-plugin/build/libs/` (должны совпадать побайтово, размер jar в сборке меняется вместе с правками Kotlin);
- убедитесь, что у `pycharm64.exe` новый PID / `StartTime` (перезапуск действительно был);
- не ориентируйтесь на `%LOCALAPPDATA%\JetBrains\PyCharm2026.3\plugins\eel-ide.zip` — там может лежать старый кэшированный zip прошлых установок.

Запасной вариант (если UI Automation недоступен или окно не нашлось): дайте пользователю точный путь к `pycharm-plugin/build/distributions/eel-ide-*.zip` для ручного выбора через `Ctrl+Shift+A` → `Install Plugin from Disk...`, либо (если пользователь уже закрыл PyCharm) выполните обычную распаковку zip в `plugins`, приведённую выше. Если версия плагина менялась, после перезапуска проверьте, что в `plugins/eel-ide/lib/` остался только один `eel-ide-*.jar`.
