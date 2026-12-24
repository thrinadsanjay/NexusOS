package org.nexusos.phonekey

import android.app.Activity
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_STRONG
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import android.hardware.biometrics.BiometricPrompt
import android.os.CancellationSignal
import java.security.Signature

/**
 * Sign [data] with the approval key after the fingerprint, face (strong) or screen-lock PIN.
 * The Keystore only lets the key sign inside this confirmed operation (CryptoObject), so no
 * code path can approve without the person.
 */
object Approval {
    fun sign(
        activity: Activity,
        title: String,
        subtitle: String,
        signature: Signature,
        data: ByteArray,
        onSigned: (String) -> Unit,
        onError: (String) -> Unit,
    ) {
        val prompt = BiometricPrompt.Builder(activity)
            .setTitle(title)
            .setSubtitle(subtitle)
            .setAllowedAuthenticators(BIOMETRIC_STRONG or DEVICE_CREDENTIAL)
            .setConfirmationRequired(true)
            .build()
        prompt.authenticate(
            BiometricPrompt.CryptoObject(signature),
            CancellationSignal(),
            activity.mainExecutor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    try {
                        val sig = result.cryptoObject?.signature ?: throw IllegalStateException("no key")
                        sig.update(data)
                        onSigned(Protocol.b64e(sig.sign()))
                    } catch (e: Exception) {
                        onError(e.message ?: "couldn't sign")
                    }
                }

                override fun onAuthenticationError(errorCode: Int, errString: CharSequence) = onError(errString.toString())
            },
        )
    }
}
