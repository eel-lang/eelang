# AGENTS.md

## Установка плагина в PyCharm после фичи

После завершения любой фичи (особенно меняющей язык, компилятор, таблицы или код плагина) нужно собрать и установить плагин в локальный PyCharm, а не ограничиваться прохождением тестов.

Окружение на этой машине:

- `JAVA_HOME` для Gradle: `C:\Users\abetkin\.jdks\jbr-25.0.5.1` (JDK 25). В Git Bash перед вызовом `./gradlew` задайте `export JAVA_HOME='C:\Users\abetkin\.jdks\jbr-25.0.5.1'`.
- `pycharmHome` уже задан в `~/.gradle/gradle.properties` (`C:/Users/abetkin/Videos/PyCharm`) — передавать `-PpycharmHome` не обязательно.
- Плагин ставится в каталог `plugins` пользовательского профиля PyCharm: `%APPDATA%\JetBrains\PyCharm2026.3\plugins` (если плагин установлен и в другие IDE — проверьте `ls -d "$APPDATA"/JetBrains/*/plugins/eel-ide` и обновите их тоже).
- В IntelliJ Platform Gradle Plugin здесь **нет** задачи `installPlugin`. При запущенном PyCharm установку выполняет **сама IDE** через свой `PluginInstaller` (см. ниже основной способ через `ideScript`-уведомление); при закрытом PyCharm — распаковкой zip в каталог `plugins`.
- Плагин собирается офлайн против локального PyCharm (`local(pycharmHome)`). Обязательно должны проходить `./gradlew test`, `./gradlew buildPlugin`, `./gradlew verifyPluginStructure` с дефолтным configuration cache и без `-x patchPluginXml` (`pycharm-plugin/CHANGELOG.md` должен содержать непустую секцию `## [Unreleased]`).

Сначала соберите zip из корня репозитория:

```bash
cd pycharm-plugin
export JAVA_HOME='C:\Users\abetkin\.jdks\jbr-25.0.5.1'
./gradlew test buildPlugin verifyPluginStructure --console=plain
```

### PyCharm запущен: уведомление с одной кнопкой «Install Eel Plugin and Restart» через `ideScript` (предпочтительно)

Это основной и проверенный на этой машине способ (PyCharm `2026.3.2`). Он полностью избегает UI Automation, `SendKeys`, перехвата фокуса окна и буфера обмена.

Как работает механизм:

- В PyCharm есть встроенный `ApplicationStarter` `ideScript` (`com.intellij.ide.script.IdeScriptStarter`, наследник `ApplicationStarterBase`: `isHeadless() == false`, `canProcessExternalCommandLine() == true`). Повторный запуск `C:\Users\abetkin\Videos\PyCharm\bin\pycharm64.exe ideScript <путь к .groovy>` передаётся в **уже запущенный** процесс PyCharm по его штатному single-instance каналу (`CommandLineProcessor.processApplicationStarters`), **не создаёт новый процесс IDE** и исполняет `.groovy` скрипт через встроенный Groovy JSR-223 движок прямо внутри JVM PyCharm.
- Скрипт создаёт **одно sticky-уведомление** через зарегистрированную группу `"IDE and Plugin Updates"` (`displayType="STICKY_BALLOON"` — не исчезает сама по таймеру, также лежит в колокольчике / окне Notifications) с **одной кнопкой** `Install Eel Plugin and Restart`.
- **Перезапуск и установка происходят только по клику пользователя по этой кнопке.** Агент сам никогда не нажимает кнопку, не вызывает `restart()` и не убивает процесс PyCharm. В сообщении пользователю явно скажите, что уведомление уже ждёт его в PyCharm и нужно нажать кнопку.
- По клику скрипт вызывает **штатный установщик самой IDE** `PluginInstaller.installFromDisk(...)` — тот же путь, что и `Install Plugin from Disk`: проверки дескриптора/совместимости/зависимостей и постановка пакета в отложенную очередь `installAfterRestart`, которая умеет обходить заблокированный Windows jar `eel-ide-*.jar`. При успехе в колбэке ставится штатный мягкий перезапуск `ApplicationManager.getApplication().restart()`.

Порядок действий агента:

1. Сохраните скрипт ниже в файл `%TEMP%\eel_install_plugin_notify.groovy` через инструмент `Write` (именно `Write` — **не** через bash/Python-замены строк, чтобы не испортить `\n` в строках Groovy). Текст скрипта полностью в ASCII — проблем с кодировкой не будет.
2. Запустите из Git Bash:

   ```bash
   "/c/Users/abetkin/Videos/PyCharm/bin/pycharm64.exe" ideScript "$(cygpath -w "$LOCALAPPDATA/Temp/eel_install_plugin_notify.groovy")"
   ```

   (В Git Bash `/tmp` тоже указывает на `%LOCALAPPDATA%\Temp` — можно положить файл туда и передать `$(cygpath -w /tmp/eel_install_plugin_notify.groovy)`.)
3. **Обязательно проверьте, что скрипт отработал внутри IDE.** `pycharm64.exe ideScript ...` возвращает код выхода `0` **даже если Groovy-скрипт упал с исключением внутри PyCharm** — ошибки лишь пишутся в лог. Поэтому через 4–5 секунд после запуска проверьте оба признака:
   - в `%TEMP%` появился файл `eel_notify_shown.txt` (скрипт пишет его внутри `invokeLater` сразу после `notification.notify(project)`);
   - в `%LOCALAPPDATA%\JetBrains\PyCharm2026.3\log\idea.log` есть строка `EelPluginUpdateNotify - Eel install-and-restart notification shown` и нет свежих `ERROR`/`Exception` от нашего скрипта (`grep -E "EelPluginUpdateNotify|Exception" "$LOCALAPPDATA/JetBrains/PyCharm2026.3/log/idea.log" | tail -20`).

   Если маркера нет — уведомление НЕ показано: смотрите исключение в `idea.log` и при необходимости используйте запасные варианты ниже (не сообщайте пользователю, что уведомление висит, пока не подтверждён маркер).
4. При желании проверить изнутри IDE, что активно ровно одно такое уведомление и в нём ровно одна кнопка, можно запустить ещё один короткий `ideScript` с `NotificationsManager.getNotificationsManager().getNotificationsOfType(Notification.class, project)` и фильтром по `title`/`isExpired()` (`actions` через `getActions()`). Не вызывайте `NotificationsManager.getInstance()` — у класса статический метод называется `getNotificationsManager()`.
5. Сразу после подтверждения показа **удалите временный `.groovy` файл**: уведомление и замыкание кнопки уже живут в памяти JVM PyCharm и от файла на диске больше не зависят (проверено вживую). Также удалите маркер показа. Маркеры `eel_install_clicked.txt` / `eel_install_staged.txt` / `eel_install_error.txt` (появляются после клика пользователя) удалите при финальной проверке после перезапуска; если Windows на долю секунды держит маркер (`PermissionError`) — повторите удаление с паузой.
6. Сообщите пользователю, где найти уведомление (sticky-балун в углу окна PyCharm или колокольчик/Notifications) и что по клику `Install Eel Plugin and Restart` IDE сама поставит zip и мягко перезапустится. После перезапуска выполните проверку из раздела «Проверка после перезапуска» ниже.

Готовый проверенный Groovy-скрипт (берёт самый свежий `eel-ide-*.zip` из `build/distributions`):

```groovy
import com.intellij.ide.plugins.InstalledPluginsTableModel
import com.intellij.ide.plugins.PluginEnabler
import com.intellij.ide.plugins.PluginInstallCallbackData
import com.intellij.ide.plugins.PluginInstaller
import com.intellij.notification.NotificationAction
import com.intellij.notification.NotificationGroupManager
import com.intellij.notification.NotificationType
import com.intellij.openapi.application.ApplicationManager
import com.intellij.openapi.diagnostic.Logger
import com.intellij.openapi.project.ProjectManager

import java.nio.file.Files
import java.nio.file.Paths
import java.util.concurrent.atomic.AtomicBoolean
import java.util.function.BiConsumer
import java.util.function.Consumer

def LOG = Logger.getInstance("EelPluginUpdateNotify")
def distDir = new File("C:/Users/abetkin/Saved Games/eelang/pycharm-plugin/build/distributions")
def candidates = distDir.listFiles({ dir, name -> new File(dir, name).isFile() && name.startsWith("eel-ide-") && name.endsWith(".zip") } as java.io.FilenameFilter)
def zipFile = (candidates == null || candidates.length == 0) ? null : candidates.toList().sort { a, b -> b.lastModified() <=> a.lastModified() }[0].toPath()
def markerDir = Paths.get(System.getProperty("java.io.tmpdir"))

if (zipFile == null || !Files.exists(zipFile)) {
    Files.write(markerDir.resolve("eel_notify_error.txt"), "no eel-ide-*.zip in build/distributions".getBytes("UTF-8"))
    LOG.error("Eel plugin zip not found in " + distDir)
    return
}

ApplicationManager.getApplication().invokeLater({
    try {
        def project = ProjectManager.getInstance().openProjects.find { it != null && !it.isDisposed() }
        def scheduled = new AtomicBoolean(false)

        def notification = NotificationGroupManager.getInstance()
            .getNotificationGroup("IDE and Plugin Updates")
            .createNotification(
                "Eel plugin ready to install",
                "Install " + zipFile.getFileName() + " and restart PyCharm.",
                NotificationType.INFORMATION
            )

        def action = NotificationAction.createSimple("Install Eel Plugin and Restart", {
            try {
                Files.write(markerDir.resolve("eel_install_clicked.txt"), (System.currentTimeMillis() as String).getBytes("UTF-8"))
                def model = new InstalledPluginsTableModel(project)
                def onInstalled = { PluginInstallCallbackData data ->
                    if (scheduled.compareAndSet(false, true)) {
                        Files.write(markerDir.resolve("eel_install_staged.txt"), ("staged restartNeeded=" + data.restartNeeded + " time=" + System.currentTimeMillis()).getBytes("UTF-8"))
                        notification.expire()
                        ApplicationManager.getApplication().invokeLater({
                            LOG.warn("Restarting PyCharm to apply Eel plugin update")
                            ApplicationManager.getApplication().restart()
                        } as Runnable)
                    }
                } as Consumer
                def onUpdateSource = { pluginId, source ->
                    // no-op
                } as BiConsumer

                PluginInstaller.installFromDisk(
                    model,
                    PluginEnabler.HEADLESS,
                    zipFile,
                    project,
                    null,
                    onInstalled,
                    onUpdateSource
                )
            } catch (Throwable t) {
                LOG.error("Eel plugin install failed", t)
                try {
                    Files.write(markerDir.resolve("eel_install_error.txt"), String.valueOf(t).getBytes("UTF-8"))
                } catch (Throwable ignored) {
                }
                NotificationGroupManager.getInstance()
                    .getNotificationGroup("IDE and Plugin Updates")
                    .createNotification("Eel plugin install failed", String.valueOf(t), NotificationType.ERROR)
                    .notify(project)
            }
        } as Runnable)

        notification.addAction(action)
        notification.notify(project)

        Files.write(markerDir.resolve("eel_notify_shown.txt"),
            ("shown time=" + System.currentTimeMillis() + " zip=" + zipFile.getFileName() + " project=" + (project != null ? project.name : "null")).getBytes("UTF-8"))
        LOG.warn("Eel install-and-restart notification shown")
    } catch (Throwable t) {
        LOG.error("Failed to create Eel update notification", t)
        try {
            Files.write(markerDir.resolve("eel_notify_error.txt"), String.valueOf(t).getBytes("UTF-8"))
        } catch (Throwable ignored) {
        }
    }
} as Runnable)
```

Важные нюансы скрипта (все проверены на этой машине):

- **Не вызывайте `PluginInstaller.installPluginFromCallbackData(data)` вместо своего колбэка:** этот метод сам открывает штатный диалог перезапуска (`shutdownOrRestartAppAfterInstall`), и у пользователя получится второй диалог вместо одной кнопки. `installFromDisk` уже выполнил постановку `installAfterRestart` до вызова колбэка — достаточно `restart()`.
- `restart()` вызывается **только внутри `onInstalled` колбэка успеха** (не после `try` безусловно): если `installFromDisk` показал ошибку и вернулся без `callback.accept`, перезапуска не будет. При исключении срабатывает `catch` и показывается уведомление об ошибке без перезапуска.
- Колбэк `onInstalled` может быть вызван повторно для зависимых плагинов, а весь `installFromDisk` идёт синхронно на EDT — поэтому `AtomicBoolean` защищает от двойного `restart()`, а сам `restart()` откладывается через `invokeLater`, чтобы `installFromDisk` успел завершиться и вернуться из модального прогресса.
- Создание уведомления и `notify(project)` выполняются внутри `ApplicationManager.getApplication().invokeLater(...)`, а тело скрипта завершается сразу — `ideScript` не ждёт нажатия кнопки и не висит.
- В Groovy всегда вызывайте Java-методы со скобками: `isDisposed()`, `isDispatchThread()`, `getOpenFiles()` (у `FileEditorManager` есть `getOpenFiles()`, а `getAllFiles()` нет), `getID()`. Без скобок Groovy трактует их как свойства и падает с `MissingPropertyException`. У `NotificationsManager` статический метод — `getNotificationsManager()`, не `getInstance()`.
- Если менялись **Python-файлы ядра (`eel/*.py`, `eel/*.escript`)**, а не только плагин: плагин переприсваивается перезапуском IDE, но **уже запущенное ядро Jupyter ноутбука держит старый Python-код и старый `escript` в памяти своего процесса** — для проверки изменений ядра пользователь должен **перезапустить ядро ноутбука** (Restart Kernel) или открыть новое ядро. Укажите это в отчёте.

### Проверка после перезапуска

После того как пользователь нажал кнопку в уведомлении и PyCharm перезапустился, проверьте установку по реальным файлам и процессу, а не по кэшу очереди:

- сравните SHA-256 установленного `%APPDATA%\JetBrains\PyCharm2026.3\plugins\eel-ide\lib\eel-ide-<версия>.jar` с jar из `pycharm-plugin/build/libs/eel-ide-<версия>.jar` (должны совпадать побайтово);
- убедитесь, что у `pycharm64.exe` новый PID / `StartTime` (перезапуск действительно был — если пользователь ещё не нажал кнопку, PID и `StartTime` останутся прежними, а jar на диске ещё старым);
- убедитесь, что в `plugins/eel-ide/lib/` лежит только один `eel-ide-*.jar` (при смене версии старый jar удаляет установщик при перезапуске; проверьте явно);
- не ориентируйтесь на `%LOCALAPPDATA%\JetBrains\PyCharm2026.3\plugins\eel-ide.zip` — там может лежать старый кэшированный zip прошлых установок;
- проверьте, нет ли такой же копии `eel-ide` в `plugins` других установленных IDE (`ls -d "$APPDATA"/JetBrains/*/plugins/eel-ide`) и обновите/проверьте их аналогично, если они есть.

Если плагин в `plugins` стоял в нескольких IDE, а нужно обновить только одну или несколько открытых — ориентируйтесь на проверку по `ls -d`.

### PyCharm закрыт: установка распаковкой zip

Если PyCharm закрыт (проверьте `Get-Process pycharm64` — процесс должен отсутствовать), распаковка работает напрямую. При смене версии заранее удалите старый `eel-ide-<старая версия>.jar` в `plugins/eel-ide/lib/`.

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

После распаковки в закрытый PyCharm плагин подхватится при следующем запуске IDE пользователем; если пользователь не просил запускать IDE сам — просто сообщите, что установка выполнена и необходим запуск/перезапуск PyCharm.

### Запасной вариант при запущенном PyCharm, если `ideScript` не сработал

1. Ручной путь без агента-UI: дайте пользователю точный путь к `pycharm-plugin/build/distributions/eel-ide-*.zip` для выбора через `Ctrl+Shift+A` → `Install Plugin from Disk...` в **главном проектном окне PyCharm** (не в окне просмотра `.patch` / diff — там Find Action не открывается). После выбора PyCharm покажет свою кнопку **Restart PyCharm**, которую пользователь нажимает сам. Агент перезапуск не нажимает.
2. UI Automation (`SendKeys` + `Install Plugin from Disk`): на этой машине способ оказался **ненадёжным** на практике — используйте его только если `ideScript` и ручной вариант недоступны, предварительно предупредив пользователя, что окно PyCharm станет активным на несколько секунд и клавиши трогать не нужно. Найденные ловушки:
   - видимое окно `pycharm64` может оказаться отдельным окном просмотра патча `DB - ...patch` (единственным видимым `SunAwtFrame` процесса), где `Ctrl+Shift+A` вообще не открывает окно действий — проверяйте по `MainWindowTitle` и после `Ctrl+Shift+A` смотрите, появилось ли новое видимое окно;
   - `EnumWindows` с колбэком через PowerShell scriptblock-делегат в этой среде молча возвращал пустой список окон — для энумерации писать статический C# класс с делегатом внутри C#;
   - `SetForegroundWindow` без `AttachThreadInput` часто не перехватывает фокус у другого активного приложения (например Firefox), и нажатия уходят в чужое окно — проверять `GetForegroundWindow()`/PID перед каждым `SendKeys` и прерывать скрипт, если фокус не у PyCharm;
   - `Set-Clipboard` между переводом окна в фокус и `SendKeys` может переключить активное окно (хуки буфера обмена) — класть текст в буфер ДО активации окна, сохранять старый буфер и возвращать его в `finally`;
   - `.ps1` с кириллицей без UTF-8 BOM Windows PowerShell 5.1 читает как cp1251, и строки ломаются на кавычках — писать `.ps1` только в ASCII или добавлять UTF-8 BOM;
   - принудительно PyCharm **никогда не убивайте** и `taskkill` не вызывайте.
