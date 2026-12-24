/*   SPDX-License-Identifier: GPL-3.0-or-later */
#include "StorageModel.h"

#include "utils/Logger.h"

#include <QCoreApplication>
#include <QFile>
#include <QJsonDocument>

StorageModel::StorageModel( QObject* parent )
    : QObject( parent )
{
    m_timer.setSingleShot( true );
    m_timer.setInterval( 250 );  // edits in quick succession are checked once
    connect( &m_timer, &QTimer::timeout, this, &StorageModel::startCheck );
}

QString
StorageModel::tool()
{
    return QStringLiteral( "/usr/libexec/nexusos/nexusos-storage" );
}

QJsonObject
StorageModel::runJson( const QStringList& args, QString* error, int timeoutMs )
{
    QProcess process;
    process.start( tool(), args );
    if ( !process.waitForFinished( timeoutMs ) )
    {
        process.kill();
        process.waitForFinished( 2000 );
        if ( error )
        {
            *error = QCoreApplication::translate( "StorageModel", "The storage tool did not answer." );
        }
        return {};
    }
    const QByteArray err = process.readAllStandardError().trimmed();
    if ( process.exitStatus() != QProcess::NormalExit || process.exitCode() != 0 )
    {
        if ( error )
        {
            // the engine's messages read "nexusos-storage: <problem>"
            QString message = QString::fromUtf8( err ).split( '\n' ).last();
            message.remove( QStringLiteral( "nexusos-storage: " ) );
            *error = message.isEmpty() ? QCoreApplication::translate( "StorageModel", "The storage tool failed." )
                                       : message;
        }
        cWarning() << "nexusos-storage" << args << "failed:" << err;
        return {};
    }
    QJsonParseError parseError;
    const QJsonDocument doc = QJsonDocument::fromJson( process.readAllStandardOutput(), &parseError );
    if ( parseError.error != QJsonParseError::NoError || !doc.isObject() )
    {
        if ( error )
        {
            *error = QCoreApplication::translate( "StorageModel", "The storage tool gave no usable answer." );
        }
        return {};
    }
    return doc.object();
}

QString
StorageModel::humanSize( qint64 mib )
{
    if ( mib < 0 )
    {
        return QStringLiteral( "—" );
    }
    if ( mib < 1024 )
    {
        return QCoreApplication::translate( "StorageModel", "%1 MiB" ).arg( mib );
    }
    const double gib = double( mib ) / 1024.0;
    return QCoreApplication::translate( "StorageModel", "%1 GiB" ).arg( gib, 0, 'f', gib < 100 ? 1 : 0 );
}

void
StorageModel::rescan()
{
    m_scanError.clear();
    m_scan = runJson( { QStringLiteral( "scan" ) }, &m_scanError );
    if ( m_dir.isValid() && !m_scan.isEmpty() )
    {
        QFile file( m_dir.filePath( QStringLiteral( "scan.json" ) ) );
        if ( file.open( QIODevice::WriteOnly | QIODevice::Truncate ) )
        {
            file.write( QJsonDocument( m_scan ).toJson( QJsonDocument::Compact ) );
        }
    }
    m_layoutCurrent = false;
    Q_EMIT scanned();
    if ( !m_plan.isEmpty() )
    {
        m_timer.start();
    }
}

QJsonObject
StorageModel::disk( const QString& path ) const
{
    for ( const auto& d : m_scan.value( QStringLiteral( "disks" ) ).toArray() )
    {
        if ( d.toObject().value( QStringLiteral( "path" ) ).toString() == path )
        {
            return d.toObject();
        }
    }
    return {};
}

QJsonObject
StorageModel::automaticPlan( const QString& mode,
                             const QStringList& disks,
                             const QString& fs,
                             int swapMib,
                             bool encrypt,
                             QString* error ) const
{
    QStringList args { QStringLiteral( "auto" ), QStringLiteral( "--mode" ), mode, QStringLiteral( "--fs" ), fs };
    for ( const QString& d : disks )
    {
        args << QStringLiteral( "--disk" ) << d;
    }
    if ( encrypt )
    {
        args << QStringLiteral( "--encrypt" );
    }
    if ( swapMib >= 0 )
    {
        args << QStringLiteral( "--swap-mib" ) << QString::number( swapMib );
    }
    const QString scanFile = m_dir.filePath( QStringLiteral( "scan.json" ) );
    if ( QFile::exists( scanFile ) )
    {
        args << QStringLiteral( "--scan" ) << scanFile;
    }
    return runJson( args, error );
}

void
StorageModel::setPlan( const QJsonObject& plan )
{
    m_plan = plan;
    m_layoutCurrent = false;
    m_timer.start();
}

void
StorageModel::startCheck()
{
    if ( m_running )
    {
        m_pending = true;  // check again when the running check ends
        return;
    }
    if ( !m_dir.isValid() || m_scan.isEmpty() || m_plan.isEmpty() )
    {
        return;
    }
    QFile file( m_dir.filePath( QStringLiteral( "plan.json" ) ) );
    if ( !file.open( QIODevice::WriteOnly | QIODevice::Truncate ) )
    {
        return;
    }
    file.write( QJsonDocument( m_plan ).toJson( QJsonDocument::Compact ) );
    file.close();
    m_pending = false;
    m_running = true;
    m_process = new QProcess( this );
    connect( m_process,
             qOverload< int, QProcess::ExitStatus >( &QProcess::finished ),
             this,
             &StorageModel::checkFinished );
    m_process->start( tool(),
                      { QStringLiteral( "check" ),
                        file.fileName(),
                        QStringLiteral( "--scan" ),
                        m_dir.filePath( QStringLiteral( "scan.json" ) ) } );
}

void
StorageModel::checkFinished( int exitCode, QProcess::ExitStatus status )
{
    m_running = false;
    QProcess* process = m_process;
    m_process = nullptr;
    if ( m_pending )  // the plan changed meanwhile: this result is already old
    {
        process->deleteLater();
        startCheck();
        return;
    }
    m_checkError.clear();
    if ( status == QProcess::NormalExit && exitCode == 0 )
    {
        const QJsonDocument doc = QJsonDocument::fromJson( process->readAllStandardOutput() );
        m_layout = doc.object();
        m_layoutCurrent = doc.isObject();
    }
    else
    {
        m_layout = {};
        m_layoutCurrent = false;
        m_checkError = QString::fromUtf8( process->readAllStandardError() ).trimmed();
        cWarning() << "nexusos-storage check failed:" << m_checkError;
    }
    process->deleteLater();
    Q_EMIT checked();
}

QStringList
StorageModel::errors() const
{
    QStringList list;
    if ( !m_scanError.isEmpty() )
    {
        list << m_scanError;
    }
    if ( !m_checkError.isEmpty() )
    {
        list << QCoreApplication::translate( "StorageModel", "The layout could not be checked: %1" ).arg( m_checkError );
    }
    for ( const auto& e : m_layout.value( QStringLiteral( "errors" ) ).toArray() )
    {
        list << e.toString();
    }
    return list;
}

QStringList
StorageModel::warnings() const
{
    QStringList list;
    for ( const auto& w : m_layout.value( QStringLiteral( "warnings" ) ).toArray() )
    {
        list << w.toString();
    }
    return list;
}

bool
StorageModel::isValid() const
{
    return m_layoutCurrent && !checking() && !m_plan.isEmpty() && errors().isEmpty();
}

qint64
StorageModel::resolvedSize( int index ) const
{
    for ( const auto& lv : m_layout.value( QStringLiteral( "lvs" ) ).toArray() )
    {
        const auto o = lv.toObject();
        if ( o.value( QStringLiteral( "item" ) ).toInt( -1 ) == index )
        {
            return qint64( o.value( QStringLiteral( "size_mib" ) ).toDouble() );
        }
    }
    const auto disks = m_layout.value( QStringLiteral( "disks" ) ).toObject();
    for ( const auto& d : disks )
    {
        for ( const auto& p : d.toObject().value( QStringLiteral( "new" ) ).toArray() )
        {
            const auto o = p.toObject();
            if ( o.value( QStringLiteral( "item" ) ).toInt( -1 ) == index )
            {
                return qint64( o.value( QStringLiteral( "size_mib" ) ).toDouble() );
            }
        }
    }
    return -1;
}
