import QtQuick
import QtQuick.Controls.Basic as B
import QtQuick.Layouts
import QtWebEngine
import NexusBrowser

// Passkeys and security keys (WebAuthn). Qt WebEngine leaves the prompts to the browser: without
// them a site's passkey request waits forever. Linux has no built-in passkey store, so the
// authenticator is a FIDO2 security key (USB or NFC); this dialog guides through it.
B.Popup {
    id: dlg
    objectName: "passkeyDialog"
    property var request: null
    property string site: ""
    readonly property int st: request ? request.state : -1
    readonly property var pin: request ? request.pinRequest : null
    readonly property bool collectingPin: st === WebEngineWebAuthUxRequest.WebAuthUxState.CollectPin
    readonly property bool choosing: st === WebEngineWebAuthUxRequest.WebAuthUxState.SelectAccount
    readonly property bool failed: st === WebEngineWebAuthUxRequest.WebAuthUxState.RequestFailed

    function show(req, host) {
        if (request && request !== req) finish()
        request = req
        site = host
        pinField.text = ""
        pinRepeat.text = ""
        open()
    }

    // Detach first, then cancel: cancelling changes the state, which closes the dialog again.
    function finish() {
        const r = request
        request = null
        if (r && r.state !== WebEngineWebAuthUxRequest.WebAuthUxState.Completed
              && r.state !== WebEngineWebAuthUxRequest.WebAuthUxState.Cancelled) r.cancel()
    }

    function failureText(reason) {
        switch (reason) {
        case WebEngineWebAuthUxRequest.RequestFailureReason.Timeout: return "No security key responded in time. Insert your key and try again."
        case WebEngineWebAuthUxRequest.RequestFailureReason.KeyNotRegistered: return "This security key isn't registered with " + site + "."
        case WebEngineWebAuthUxRequest.RequestFailureReason.KeyAlreadyRegistered: return "This security key is already registered with " + site + "."
        case WebEngineWebAuthUxRequest.RequestFailureReason.SoftPinBlock: return "Too many wrong PINs. Remove and reinsert the key, then try again."
        case WebEngineWebAuthUxRequest.RequestFailureReason.HardPinBlock: return "The key is locked after too many wrong PINs. It has to be reset with its maker's tool."
        case WebEngineWebAuthUxRequest.RequestFailureReason.AuthenticatorRemovedDuringPinEntry: return "The key was removed while entering the PIN."
        case WebEngineWebAuthUxRequest.RequestFailureReason.AuthenticatorMissingResidentKeys: return "This key can't store passkeys. Use a FIDO2 key that supports passkeys (resident keys)."
        case WebEngineWebAuthUxRequest.RequestFailureReason.AuthenticatorMissingUserVerification: return "This key has no PIN or fingerprint, which " + site + " requires. Set a PIN on the key first."
        case WebEngineWebAuthUxRequest.RequestFailureReason.AuthenticatorMissingLargeBlob: return "This key doesn't support what " + site + " asks for."
        case WebEngineWebAuthUxRequest.RequestFailureReason.NoCommonAlgorithms: return "This key doesn't support the algorithms " + site + " asks for."
        case WebEngineWebAuthUxRequest.RequestFailureReason.StorageFull: return "The key has no room for another passkey. Delete one with its maker's tool."
        case WebEngineWebAuthUxRequest.RequestFailureReason.UserConsentDenied: return "Cancelled on the key."
        default: return "The security key couldn't complete the request."
        }
    }

    function pinProblem() {
        if (!pin) return ""
        switch (pin.error) {
        case WebEngineWebAuthUxRequest.PinEntryError.WrongPin: return "Wrong PIN" + (pin.remainingAttempts > 0 ? " · " + pin.remainingAttempts + " tries left" : "")
        case WebEngineWebAuthUxRequest.PinEntryError.TooShort: return "The PIN needs at least " + pin.minPinLength + " characters"
        case WebEngineWebAuthUxRequest.PinEntryError.InvalidCharacters: return "The PIN has characters the key doesn't accept"
        case WebEngineWebAuthUxRequest.PinEntryError.SameAsCurrentPin: return "Choose a PIN different from the current one"
        case WebEngineWebAuthUxRequest.PinEntryError.InternalUvLocked: return "Fingerprint is locked on the key: use the PIN"
        default: return ""
        }
    }

    readonly property bool newPin: !!pin && pin.reason !== WebEngineWebAuthUxRequest.PinEntryReason.Challenge
    readonly property bool pinOk: pinField.text.length >= (pin ? Math.max(4, pin.minPinLength) : 4) && (!newPin || pinField.text === pinRepeat.text)

    function submitPin() { if (pinOk) { request.setPin(pinField.text); pinField.text = ""; pinRepeat.text = "" } }
    function cancelRequest() { close() }  // onClosed cancels

    Connections {
        target: dlg.request
        function onStateChanged() {
            if (dlg.st === WebEngineWebAuthUxRequest.WebAuthUxState.Completed || dlg.st === WebEngineWebAuthUxRequest.WebAuthUxState.Cancelled) {
                dlg.request = null
                dlg.close()
            }
            if (dlg.collectingPin) pinField.forceActiveFocus()
        }
    }

    modal: true
    closePolicy: B.Popup.CloseOnEscape
    onClosed: finish()
    anchors.centerIn: B.Overlay.overlay
    width: 420
    padding: 22
    background: Rectangle { radius: 14; color: Theme.c.popup; border.color: Theme.c.border }

    contentItem: ColumnLayout {
        spacing: 12
        RowLayout {
            spacing: 10
            Icon { name: "key"; size: 22; color: dlg.failed ? Theme.c.negative : Theme.c.accent }
            Text {
                Layout.fillWidth: true
                text: dlg.failed ? "Passkey didn't work" : dlg.collectingPin ? (dlg.newPin ? "Set a PIN for your security key" : "Enter your security key's PIN")
                    : dlg.choosing ? "Choose an account" : "Use a passkey for " + dlg.site
                color: Theme.c.text; font.family: Theme.fontFamily; font.pixelSize: 17; font.weight: Font.DemiBold; wrapMode: Text.Wrap
            }
        }

        // waiting for the key (NotStarted / Discovery / FinishTokenCollection)
        Text {
            visible: !dlg.failed && !dlg.collectingPin && !dlg.choosing
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: dlg.st === WebEngineWebAuthUxRequest.WebAuthUxState.FinishTokenCollection ? "Touch your security key now."
                : "Insert your security key (USB) or hold it to the reader, then touch it when it blinks.\n\nThis computer has no built-in passkey store: a FIDO2 security key is needed."
            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 13
        }

        // several passkeys for this site on the key
        Repeater {
            model: dlg.choosing && dlg.request ? dlg.request.userNames : []
            Button2 {
                required property string modelData
                Layout.fillWidth: true
                text: modelData
                onClicked: dlg.request.setSelectedAccount(modelData)
            }
        }

        // PIN
        ColumnLayout {
            visible: dlg.collectingPin
            Layout.fillWidth: true
            spacing: 8
            B.TextField {
                id: pinField
                objectName: "passkeyPin"
                Layout.fillWidth: true
                echoMode: TextInput.Password
                placeholderText: dlg.newPin ? "New PIN" : "PIN"
                color: Theme.c.text
                background: Rectangle { radius: 8; color: Theme.c.field; border.color: pinField.activeFocus ? Theme.c.accent : Theme.c.border }
                onAccepted: dlg.newPin ? pinRepeat.forceActiveFocus() : dlg.submitPin()
            }
            B.TextField {
                id: pinRepeat
                visible: dlg.newPin
                Layout.fillWidth: true
                echoMode: TextInput.Password
                placeholderText: "Repeat the PIN"
                color: Theme.c.text
                background: Rectangle { radius: 8; color: Theme.c.field; border.color: pinRepeat.activeFocus ? Theme.c.accent : Theme.c.border }
                onAccepted: dlg.submitPin()
            }
            Text {
                visible: text !== ""
                Layout.fillWidth: true; wrapMode: Text.Wrap
                text: dlg.pinProblem() || (dlg.newPin && pinRepeat.text !== "" && pinField.text !== pinRepeat.text ? "The PINs don't match" : "")
                color: Theme.c.negative; font.family: Theme.fontFamily; font.pixelSize: 12
            }
        }

        Text {
            visible: dlg.failed
            Layout.fillWidth: true; wrapMode: Text.Wrap
            text: dlg.failed && dlg.request ? dlg.failureText(dlg.request.requestFailureReason) : ""
            color: Theme.c.textSecondary; font.family: Theme.fontFamily; font.pixelSize: 13
        }

        RowLayout {
            Layout.alignment: Qt.AlignRight
            spacing: 8
            Button2 { text: dlg.failed ? "Close" : "Cancel"; onClicked: dlg.cancelRequest() }
            Button2 { visible: dlg.failed; text: "Try again"; primary: true; onClicked: dlg.request.retry() }
            Button2 { visible: dlg.collectingPin; text: "Continue"; primary: true; enabled: dlg.pinOk; onClicked: dlg.submitPin() }
        }
    }
}
