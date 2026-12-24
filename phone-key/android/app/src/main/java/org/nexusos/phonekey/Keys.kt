package org.nexusos.phonekey

import android.content.Context
import android.content.pm.PackageManager
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Keys in the Android Keystore. Private keys are created inside it (StrongBox when the phone
 * has one) and can't be exported: only signatures leave the phone.
 *
 * Per paired computer:
 *  - a device key that signs requests (who is asking; usable without unlocking the phone);
 *  - an approval key that signs sign-in challenges and needs the fingerprint, face or PIN
 *    for every single use.
 */
object Keys {
    private const val STORE = "AndroidKeyStore"
    private const val WRAP = "nexus.wrap"

    private fun keystore() = KeyStore.getInstance(STORE).apply { load(null) }

    fun deviceAlias(pairingId: String) = "nexus.$pairingId.device"
    fun approvalAlias(pairingId: String) = "nexus.$pairingId.approval"

    private fun strongBox(ctx: Context) = ctx.packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)

    /** Create both keys for a new pairing; returns their public keys (X.509 SPKI, base64url). */
    fun create(ctx: Context, pairingId: String): Pair<String, String> {
        val device = generate(ctx, deviceAlias(pairingId), userPresence = false)
        val approval = generate(ctx, approvalAlias(pairingId), userPresence = true)
        return Protocol.b64e(device) to Protocol.b64e(approval)
    }

    private fun generate(ctx: Context, alias: String, userPresence: Boolean): ByteArray {
        fun spec(strong: Boolean) = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setIsStrongBoxBacked(strong)
            .apply {
                if (userPresence) {
                    setUserAuthenticationRequired(true)
                    // 0 seconds: every signature needs its own fingerprint/face/PIN confirmation.
                    setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
                    setInvalidatedByBiometricEnrollment(false)
                }
            }
            .build()
        val gen = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE)
        val pair = try {
            gen.initialize(spec(strongBox(ctx)))
            gen.generateKeyPair()
        } catch (_: StrongBoxUnavailableException) {
            gen.initialize(spec(false))
            gen.generateKeyPair()
        }
        return pair.public.encoded
    }

    private fun privateKey(alias: String): PrivateKey =
        keystore().getKey(alias, null) as? PrivateKey ?: throw IllegalStateException("key missing; pair again")

    /** Sign a request with the device key (no user presence needed). */
    fun signRequest(pairingId: String, data: ByteArray): String =
        Protocol.b64e(Signature.getInstance("SHA256withECDSA").run { initSign(privateKey(deviceAlias(pairingId))); update(data); sign() })

    /** A Signature bound to the approval key, for BiometricPrompt's CryptoObject. */
    fun approvalSignature(pairingId: String): Signature =
        Signature.getInstance("SHA256withECDSA").apply { initSign(privateKey(approvalAlias(pairingId))) }

    fun delete(pairingId: String) {
        val ks = keystore()
        for (alias in listOf(deviceAlias(pairingId), approvalAlias(pairingId))) if (ks.containsAlias(alias)) ks.deleteEntry(alias)
    }

    // ------------------------------------------------------------ secrets at rest
    private fun wrapKey(): SecretKey {
        val ks = keystore()
        (ks.getKey(WRAP, null) as? SecretKey)?.let { return it }
        val gen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        gen.init(
            KeyGenParameterSpec.Builder(WRAP, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .build(),
        )
        return gen.generateKey()
    }

    /** Encrypt a small secret (the proximity key) with a Keystore AES key that never leaves it. */
    fun seal(plain: ByteArray, purpose: String): String {
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, wrapKey()) }
        c.updateAAD(purpose.toByteArray())
        return Protocol.b64e(c.iv + c.doFinal(plain))
    }

    fun open(sealed: String, purpose: String): ByteArray {
        val raw = Protocol.b64d(sealed)
        val c = Cipher.getInstance("AES/GCM/NoPadding").apply {
            init(Cipher.DECRYPT_MODE, wrapKey(), GCMParameterSpec(128, raw.copyOfRange(0, 12)))
        }
        c.updateAAD(purpose.toByteArray())
        return c.doFinal(raw.copyOfRange(12, raw.size))
    }
}
