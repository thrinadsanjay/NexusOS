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
    explicit NexusStorageJob( const QJsonObject& plan, QObject* parent = nullptr );

    QString prettyName() const override;
    QString prettyStatusMessage() const override;
    Calamares::JobResult exec() override;

private:
    QJsonObject m_plan;
};

#endif
