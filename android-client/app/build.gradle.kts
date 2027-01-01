plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}

android {
    namespace = "app.herotux.ada.remote"
    compileSdk = 35
    buildFeatures { buildConfig = true }

    defaultConfig {
        applicationId = "app.herotux.ada.remote"
        minSdk = 26
        targetSdk = 35
        versionCode = 4
        versionName = "0.1.4"
        buildConfigField("String", "APP_LABEL", "\"آدا\"")
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions {
        jvmTarget = "17"
    }
}
