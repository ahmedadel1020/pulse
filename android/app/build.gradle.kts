plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

// One version for Windows and Android. Tests pass their own.
val version = providers.gradleProperty("appVersion").orNull
    ?: Regex("""(?m)^    version: "(\d+\.\d+\.\d+)"""").find(rootDir.resolve("../package.blood").readText())!!.groupValues[1]
val keystore: String? = System.getenv("ANDROID_KEYSTORE")

android {
    namespace = "io.github.ahmedadel1020.pulse"
    compileSdk = 36
    defaultConfig {
        applicationId = "io.github.ahmedadel1020.pulse"
        minSdk = 24
        targetSdk = 36
        versionName = version
        versionCode = version.split(".").fold(0) { n, part -> n * 1000 + part.toInt() }
        buildConfigField("String", "RELEASES", "\"https://github.com/ahmedadel1020/pulse/releases\"")
        buildConfigField("String", "TITLES", "\"https://v3-cinemeta.strem.io\"")
        buildConfigField("String", "SUBTITLES", "\"https://opensubtitles-v3.strem.io\"")
        buildConfigField("String", "SUBSOURCE", "\"https://subsource.strem.top/configure\"")
    }
    buildFeatures { buildConfig = true }
    signingConfigs {
        if (keystore != null) create("release") {
            storeFile = file(keystore)
            storePassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
            keyAlias = "pulse"
            keyPassword = System.getenv("ANDROID_KEYSTORE_PASSWORD")
        }
    }
    buildTypes {
        release {
            isMinifyEnabled = true
            isShrinkResources = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"))
            signingConfig = signingConfigs.findByName("release")
        }
        debug {
            // The emulator test serves its own releases and subtitles.
            providers.gradleProperty("releasesUrl").orNull?.let {
                buildConfigField("String", "RELEASES", "\"$it\"")
                buildConfigField("String", "TITLES", "\"$it/titles\"")
                buildConfigField("String", "SUBTITLES", "\"$it/subs\"")
                buildConfigField("String", "SUBSOURCE", "\"$it/setup\"")
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    lint { checkReleaseBuilds = false }
}

kotlin { compilerOptions { jvmTarget = org.jetbrains.kotlin.gradle.dsl.JvmTarget.JVM_17 } }

dependencies {
    implementation("androidx.media3:media3-exoplayer:1.8.0")
    implementation("androidx.media3:media3-exoplayer-hls:1.8.0")
    implementation("androidx.media3:media3-ui:1.8.0")
    implementation("androidx.media3:media3-session:1.8.0")
    testImplementation("junit:junit:4.13.2")
    // Android's own is empty outside of a phone.
    testImplementation("org.json:json:20240303")
}
