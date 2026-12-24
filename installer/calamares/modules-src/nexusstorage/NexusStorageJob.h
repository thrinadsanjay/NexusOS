/*   SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEXUSSTORAGE_NEXUSSTORAGEJOB_H
#define NEXUSSTORAGE_NEXUSSTORAGEJOB_H

#include "Job.h"

#include <QJsonObject>

/// Creates the planned layout (nexusos-storage apply) and tells the later steps what it made.
class NexusStorageJob : public Calamares::Job
{
    Q_OBJECT
public:
    /// @p passphrase: for an encrypted plan; handed to the engine on standard input only.
    NexusStorageJob( const QJsonObject& plan, const QString& passphrase, QObject* parent = nullptr );

    QString prettyName() const override;
    QString prettyStatusMessage() const override;
    Calamares::JobResult exec() override;

private:
    QJsonObject m_plan;
    QString m_passphrase;
};

#endif
