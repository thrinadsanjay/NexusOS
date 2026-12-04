/* NexusOS installer storage module: data and the storage engine (nexusos-storage).
 *
 *   SPDX-License-Identifier: GPL-3.0-or-later
 *
 * The screens edit a plan (JSON, see /usr/libexec/nexusos/nexusos-storage). Every change is
 * checked by the engine in the background ("check" resolves where each partition goes, the
 * volume group size and free space, and lists problems). Nothing is written to a disk before
 * the installation runs the job (NexusStorageJob).
 */
#ifndef NEXUSSTORAGE_STORAGEMODEL_H
#define NEXUSSTORAGE_STORAGEMODEL_H

#include <QJsonArray>
#include <QJsonObject>
#include <QObject>
#include <QPointer>
#include <QProcess>
#include <QStringList>
#include <QTemporaryDir>
#include <QTimer>

class StorageModel : public QObject
{
    Q_OBJECT
public:
    explicit StorageModel( QObject* parent = nullptr );

    static QString tool();
    /// Runs the engine and waits; returns its JSON output, or an empty object and @p error.
    static QJsonObject runJson( const QStringList& args, QString* error, int timeoutMs = 120000 );
    static QString humanSize( qint64 mib );

    /// Scans the disks (synchronously); emits scanned().
    void rescan();
    const QJsonObject& scan() const { return m_scan; }
    QString scanError() const { return m_scanError; }
    QString firmware() const { return m_scan.value( QStringLiteral( "firmware" ) ).toString(); }
    qint64 ramMib() const { return qint64( m_scan.value( QStringLiteral( "ram_mib" ) ).toDouble() ); }
    QJsonObject disk( const QString& path ) const;
    QJsonArray volumeGroups() const { return m_scan.value( QStringLiteral( "vgs" ) ).toArray(); }

    /// An automatic plan from the engine (mode "standard" or "lvm"); swapMib < 0: like the memory.
    QJsonObject automaticPlan( const QString& mode,
                               const QStringList& disks,
                               const QString& fs,
                               int swapMib,
                               bool encrypt,
                               QString* error ) const;

    const QJsonObject& plan() const { return m_plan; }
    /// Replaces the plan and checks it in the background (emits checked()).
    void setPlan( const QJsonObject& plan );
    const QJsonObject& layout() const { return m_layout; }
    bool checking() const { return m_running || m_pending || m_timer.isActive(); }
    /// The current plan was checked and has no errors.
    bool isValid() const;
    QStringList errors() const;
    QStringList warnings() const;

    /// Size of plan item @p index as placed by the last check (MiB, -1 unknown).
    qint64 resolvedSize( int index ) const;

Q_SIGNALS:
    void scanned();
    void checked();

private:
    void startCheck();
    void checkFinished( int exitCode, QProcess::ExitStatus status );

    QJsonObject m_scan;
    QJsonObject m_plan;
    QJsonObject m_layout;
    QString m_scanError;
    QString m_checkError;
    QTemporaryDir m_dir;
    QTimer m_timer;
    QPointer< QProcess > m_process;
    bool m_running = false;
    bool m_pending = false;
    bool m_layoutCurrent = false;
};

#endif
