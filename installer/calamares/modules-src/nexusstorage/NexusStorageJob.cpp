/*   SPDX-License-Identifier: GPL-3.0-or-later */
#include "NexusStorageJob.h"

#include "StorageModel.h"

#include "GlobalStorage.h"
#include "JobQueue.h"
#include "utils/Logger.h"

#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>

NexusStorageJob::NexusStorageJob( const QJsonObject& plan, const QString& passphrase, QObject* parent )
    : Calamares::Job( parent )
    , m_plan( plan )
    , m_passphrase( passphrase )
{
}

QString
NexusStorageJob::prettyName() const
{
    return tr( "Prepare the disks" );
}

QString
NexusStorageJob::prettyStatusMessage() const
{
    return tr( "Creating partitions, volumes and file systems…" );
}

Calamares::JobResult
NexusStorageJob::exec()
{
    const QString planFile = QDir::temp().filePath( QStringLiteral( "nexusos-storage-plan.json" ) );
    {
        QFile file( planFile );
        if ( !file.open( QIODevice::WriteOnly | QIODevice::Truncate ) )
        {
            return Calamares::JobResult::error( tr( "Could not prepare the disks." ),
                                                tr( "Cannot write %1." ).arg( planFile ) );
        }
        file.write( QJsonDocument( m_plan ).toJson( QJsonDocument::Indented ) );
    }
    cDebug() << "nexusos-storage apply" << planFile;

    QProcess process;
    const bool encrypt = m_plan.value( QStringLiteral( "encrypt" ) ).toBool();
    QStringList args { QStringLiteral( "apply" ), planFile, QStringLiteral( "--yes" ) };
    if ( encrypt )
    {
        args << QStringLiteral( "--passphrase-stdin" );
    }
    process.start( StorageModel::tool(), args );
    if ( encrypt )  // the passphrase never goes into a file or onto a command line
    {
        process.waitForStarted();
        process.write( m_passphrase.toUtf8() + '\n' );
    }
    process.closeWriteChannel();
    if ( !process.waitForFinished( 60 * 60 * 1000 ) )
    {
        process.kill();
        return Calamares::JobResult::error( tr( "Preparing the disks took too long." ) );
    }
    const QString log = QString::fromUtf8( process.readAllStandardError() );
    cDebug() << "nexusos-storage apply:" << Logger::NoQuote << log;  // every command the engine ran
    if ( process.exitStatus() != QProcess::NormalExit || process.exitCode() != 0 )
    {
        const QStringList lines = log.trimmed().split( QLatin1Char( '\n' ) );
        return Calamares::JobResult::error( tr( "The disks could not be prepared." ),
                                            lines.mid( qMax( 0, int( lines.size() ) - 25 ) ).join( QLatin1Char( '\n' ) ) );
    }
    const QByteArray output = process.readAllStandardOutput();
    QJsonParseError parseError;
    const QJsonDocument doc = QJsonDocument::fromJson( output, &parseError );
    if ( !doc.isObject() )
    {
        cWarning() << "nexusos-storage: unreadable result:" << parseError.errorString() << Logger::NoQuote
                   << QString::fromUtf8( output );
        const QStringList lines = ( log.trimmed() + QLatin1Char( '\n' ) + QString::fromUtf8( output ).trimmed() )
                                      .split( QLatin1Char( '\n' ) );
        return Calamares::JobResult::error(
            tr( "The disks were prepared, but the result could not be read." ),
            tr( "%1\n\nLast output:\n%2" )
                .arg( parseError.errorString(), lines.mid( qMax( 0, int( lines.size() ) - 20 ) ).join( QLatin1Char( '\n' ) ) ) );
    }
    // what Calamares' partition module would have stored, for mount, fstab and the boot loader
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    const QJsonObject result = doc.object();
    for ( auto it = result.begin(); it != result.end(); ++it )
    {
        gs->insert( it.key(), it.value().toVariant() );
    }
    cDebug() << "nexusos-storage: stored" << result.keys();
    return Calamares::JobResult::ok();
}
