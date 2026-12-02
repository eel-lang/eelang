import org.jetbrains.intellij.platform.gradle.TestFrameworkType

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
        "PyCharm is not found: set `pycharmHome` in ~/.gradle/gradle.properties " +
            "or the PYCHARM_HOME environment variable"
    )

dependencies {
    testImplementation("junit:junit:4.13.2")

    intellijPlatform {
        local(pycharmHome)
        // the Python plugin (the Community one; PyCharm Professional's Python plugin builds on it)
        bundledPlugin("PythonCore")
        testFramework(TestFrameworkType.Platform)
    }
}
