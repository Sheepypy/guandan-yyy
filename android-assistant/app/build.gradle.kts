plugins { id("com.android.application") }
android {
    namespace = "local.cardassist"
    compileSdk = 35
    defaultConfig { applicationId = "local.cardassist"; minSdk = 26; targetSdk = 35; versionCode = 1; versionName = "0.1" }
    compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
}

dependencies {
    implementation("com.microsoft.onnxruntime:onnxruntime-android:1.20.0")
}

val prepareCardModel by tasks.registering(Copy::class) {
    from(rootProject.file("../guandan-yolov8/artifacts/card_model.onnx"))
    into(layout.buildDirectory.dir("generated/card-model"))
}
android.sourceSets["main"].assets.srcDir(prepareCardModel)
tasks.named("preBuild") { dependsOn(prepareCardModel) }
