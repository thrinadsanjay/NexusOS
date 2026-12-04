/*   SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEXUSSTORAGE_DESTINATIONPAGE_H
#define NEXUSSTORAGE_DESTINATIONPAGE_H

#include <QJsonObject>
#include <QWidget>

class QButtonGroup;
class QCheckBox;
class QLineEdit;
class QComboBox;
class QHBoxLayout;
class QLabel;
class QRadioButton;
class QToolButton;
class StorageModel;

/// "Installation destination": the disks, automatic (standard or LVM) or custom partitioning.
class DestinationPage : public QWidget
{
    Q_OBJECT
public:
    explicit DestinationPage( StorageModel* model, QWidget* parent = nullptr );

    QStringList selectedDisks() const;
    bool customChosen() const;
    bool encryptChosen() const;
    /// The passphrase is usable (long enough, both fields match); always true without encryption.
    bool passphraseOk() const;
    QString passphrase() const;
    /// Rebuilds the disk cards after a scan.
    void refreshDisks();
    /// Builds the automatic plan for the current choices (automatic mode).
    void updateAutomaticPlan();
    /// Text for the status line (problems, or what will happen).
    void updateStatus();

Q_SIGNALS:
    void choicesChanged();

private:
    QString diskText( const QJsonObject& disk ) const;

    StorageModel* m_model;
    QHBoxLayout* m_diskRow = nullptr;
    QList< QToolButton* > m_diskButtons;
    QRadioButton* m_automatic = nullptr;
    QRadioButton* m_custom = nullptr;
    QWidget* m_automaticOptions = nullptr;
    QComboBox* m_layout = nullptr;
    QComboBox* m_fs = nullptr;
    QComboBox* m_swap = nullptr;
    QLabel* m_preview = nullptr;
    QLabel* m_customHint = nullptr;
    QCheckBox* m_encrypt = nullptr;
    QWidget* m_passphraseBox = nullptr;
    QLineEdit* m_passphrase = nullptr;
    QLineEdit* m_confirm = nullptr;
    QLabel* m_passphraseHint = nullptr;
    QLabel* m_status = nullptr;
    QString m_autoError;
};

#endif
