plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "org.nexusos.phonekey"
    compileSdk = 35

    defaultConfig {
        applicationId = "org.nexusos.phonekey"
        // API 30: per-use biometric/PIN keys (setUserAuthenticationParameters) and BiometricPrompt
        // with device credentials.
        minSdk = 30
        targetSdk = 35
        versionCode = 1
        versionName = "1.0.0-rc1"
    }

    buildTypes {
        release {
            isMinifyEnabled = true
            proguardFiles(getDefaultProguardFile("proguard-android-optimize.txt"), "proguard-rules.pro")
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
    testOptions { unitTests.isReturnDefaultValues = true }
    lint {
        abortOnError = true
        warningsAsErrors = false
    }
}

dependencies {
    // QR scanning through Google Play services (no camera permission for the app itself).
    implementation("com.google.android.gms:play-services-code-scanner:16.1.0")
    testImplementation("junit:junit:4.13.2")
    testImplementation("org.json:json:20240303")
}
