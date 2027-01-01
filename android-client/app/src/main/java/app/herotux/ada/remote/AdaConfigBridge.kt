package app.herotux.ada.remote

import android.content.Context
import android.util.Base64
import android.webkit.JavascriptInterface
import org.json.JSONObject
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties

/** Stores the dashboard password in an app-private JSON file encrypted with an Android Keystore key. */
class AdaConfigBridge(context: Context) {
    private val appContext = context.applicationContext
    private val configFile = File(appContext.filesDir, "ada-config.json")

    @JavascriptInterface
    fun loadPassword(): String {
        return try {
            if (!configFile.isFile) return ""
            val data = JSONObject(configFile.readText(Charsets.UTF_8))
            val iv = Base64.decode(data.getString("iv"), Base64.NO_WRAP)
            val ciphertext = Base64.decode(data.getString("ciphertext"), Base64.NO_WRAP)
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(128, iv))
            cipher.doFinal(ciphertext).toString(Charsets.UTF_8)
        } catch (_: Exception) {
            ""
        }
    }

    @JavascriptInterface
    fun savePassword(password: String) {
        if (password.length !in 6..256) return
        try {
            val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
            val ciphertext = cipher.doFinal(password.toByteArray(Charsets.UTF_8))
            val data = JSONObject()
                .put("version", 1)
                .put("iv", Base64.encodeToString(cipher.iv, Base64.NO_WRAP))
                .put("ciphertext", Base64.encodeToString(ciphertext, Base64.NO_WRAP))
            configFile.writeText(data.toString(), Charsets.UTF_8)
        } catch (_: Exception) {
            // Do not expose credentials or crash the WebView if secure storage is unavailable.
        }
    }

    @JavascriptInterface
    fun clearPassword() {
        try { if (configFile.exists()) configFile.delete() } catch (_: Exception) {}
    }

    private fun getOrCreateKey(): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val alias = "ada_dashboard_password_key"
        val existing = store.getKey(alias, null) as? SecretKey
        if (existing != null) return existing
        val generator = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore")
        generator.init(
            KeyGenParameterSpec.Builder(
                alias,
                KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
            )
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setRandomizedEncryptionRequired(true)
                .build()
        )
        return generator.generateKey()
    }
}
