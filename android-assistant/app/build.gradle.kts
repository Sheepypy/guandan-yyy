import java.io.StringReader
import java.util.Properties

plugins { id("com.android.application"); id("com.chaquo.python") }
android {
    namespace = "local.cardassist"
    compileSdk = 35
    defaultConfig { applicationId = "local.cardassist"; minSdk = 26; targetSdk = 35; versionCode = 1; versionName = "0.1" }
    defaultConfig.ndk.abiFilters.add("arm64-v8a")
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}

dependencies {
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")
}

val stageDeviceRecognition by tasks.registering(Exec::class) {
    val repo = rootProject.projectDir.parentFile
    val staging = layout.buildDirectory.dir("generated/device-recognition")
    val recognizer = providers.gradleProperty("levelOcrModel").orElse(
        repo.resolve("game-server/.venv/Lib/site-packages/rapidocr_onnxruntime/models/ch_PP-OCRv4_rec_infer.onnx").path)
    inputs.dir(repo.resolve("card-recognition/scripts"))
    inputs.dir(repo.resolve("game-server/src/guandan/engine"))
    inputs.files(repo.resolve("game-server/src/api/mobile_assist.py"), repo.resolve("game-server/src/api/card_tracking.py"))
    inputs.files(repo.resolve("card-recognition/artifacts/card_model.onnx"),
        repo.resolve("card-recognition/artifacts/opening-glyph-model-v3.npz"), recognizer)
    inputs.file(rootProject.file("stage_device_recognition.py"))
    outputs.dir(staging)
    commandLine("python", rootProject.file("stage_device_recognition.py"),
        repo, staging.get().asFile, recognizer.get())
}
android.sourceSets["main"].assets.srcDir(layout.buildDirectory.dir("generated/device-recognition/assets"))
tasks.named("preBuild") { dependsOn(stageDeviceRecognition) }

val localBuildPython = providers.fileContents(rootProject.layout.projectDirectory.file("local.properties"))
    .asText.map { contents ->
        Properties().apply { load(StringReader(contents)) }.getProperty("deviceBuildPython", "")
    }.filter { it.isNotBlank() }
val configuredBuildPython = providers.gradleProperty("deviceBuildPython").orElse(localBuildPython)

chaquopy {
    sourceSets.getByName("main").srcDir(layout.buildDirectory.dir("generated/device-recognition/python"))
    defaultConfig {
        version = "3.10"
        configuredBuildPython.orNull?.let { buildPython(it) }
        pyc { src = false; pip = false; stdlib = false }
        pip {
            install("numpy<2")
            install("opencv-python==4.5.1.48")
        }
    }
}

tasks.matching { it.name.endsWith("PythonSources") }.configureEach { dependsOn(stageDeviceRecognition) }

