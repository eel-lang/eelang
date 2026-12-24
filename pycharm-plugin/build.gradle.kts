import org.jetbrains.intellij.platform.gradle.TestFrameworkType
import java.io.File

plugins {
    id("org.jetbrains.kotlin.jvm")
    id("org.jetbrains.intellij.platform")
    id("org.jetbrains.changelog")
}

// The plugin is built against the PyCharm installed on the machine, so no IDE is downloaded.
// The path differs between machines: it comes from the `pycharmHome` Gradle property
// (user-level gradle.properties) or the PYCHARM_HOME environment variable — see README.md.
val pycharmHome: String = providers.gradleProperty("pycharmHome")
    .orElse(providers.environmentVariable("PYCHARM_HOME"))
    .orNull
    ?: error(
        "PyCharm is not found: pass -PpycharmHome=<path>, set `pycharmHome` in ~/.gradle/gradle.properties " +
            "or set the PYCHARM_HOME environment variable"
    )

dependencies {
    testImplementation("junit:junit:4.13.2")

    intellijPlatform {
        local(pycharmHome)
        // the Python plugin (the Community one; PyCharm Professional's Python plugin builds on it)
        bundledPlugin("PythonCore")
        // Jupyter execution listener: saves an eel notebook before its cell is sent to the kernel
        bundledPlugin("intellij.jupyter")
        // ObjectNode / TreeNode appear in public Jupyter message APIs (inspect_request / inspect_reply)
        bundledModule("intellij.libraries.jackson.databind")
        bundledModule("intellij.libraries.jackson")
        testFramework(TestFrameworkType.Platform)
        // the IntelliJ Plugin Verifier CLI, used by `./gradlew verifyPlugin`
        pluginVerifier()
    }
}

intellijPlatform {
    pluginVerification {
        ides {
            // the same PyCharm the plugin is built against: verifying against another build would
            // download it, and this machine builds offline against what is installed
            local(pycharmHome)
        }
    }
}

val eelTestsDir: File = File(rootDir, "../tests").canonicalFile

tasks.test {
    systemProperty("eel.conformance.dir", File(eelTestsDir, "conformance").absolutePath)
    systemProperty("eel.tests.dir", eelTestsDir.absolutePath)
}
