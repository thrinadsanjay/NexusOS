/*   SPDX-License-Identifier: GPL-3.0-or-later */
#include "NexusStorageViewStep.h"

#include "CustomPage.h"
#include "DestinationPage.h"
#include "NexusStorageJob.h"
#include "StorageModel.h"

#include "GlobalStorage.h"
#include "JobQueue.h"
#include "utils/Logger.h"

#include <QApplication>
#include <QJsonArray>
#include <QJsonObject>
#include <QStackedWidget>

CALAMARES_PLUGIN_FACTORY_DEFINITION( NexusStorageViewStepFactory, registerPlugin< NexusStorageViewStep >(); )

NexusStorageViewStep::NexusStorageViewStep( QObject* parent )
    : Calamares::ViewStep( parent )
    , m_model( new StorageModel( this ) )
    , m_widget( new QStackedWidget() )
    , m_destination( new DestinationPage( m_model, m_widget ) )
    , m_custom( new CustomPage( m_model, m_widget ) )
{
    m_widget->addWidget( m_destination );
    m_widget->addWidget( m_custom );
    connect( m_model, &StorageModel::checked, this, &NexusStorageViewStep::updateNext );
    connect( m_model, &StorageModel::scanned, this, &NexusStorageViewStep::updateNext );
    connect( m_destination, &DestinationPage::choicesChanged, this, &NexusStorageViewStep::updateNext );
}

NexusStorageViewStep::~NexusStorageViewStep()
{
    if ( m_widget && !m_widget->parent() )
    {
        m_widget->deleteLater();
    }
}

QString
NexusStorageViewStep::prettyName() const
{
    return tr( "Partitions" );
}

QWidget*
NexusStorageViewStep::widget()
{
    return m_widget;
}

void
NexusStorageViewStep::setConfigurationMap( const QVariantMap& )
{
}

void
NexusStorageViewStep::onActivate()
{
    storeBootSettings();
    if ( !m_scanned )
    {
        m_scanned = true;
        QApplication::setOverrideCursor( Qt::WaitCursor );
        m_model->rescan();
        QApplication::restoreOverrideCursor();
        m_destination->refreshDisks();
    }
    updateNext();
}

void
NexusStorageViewStep::storeBootSettings() const
{
    // read by the boot loader and mount steps (Calamares' partition module stored them)
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    const QString firmware = m_model->firmware().isEmpty() ? QStringLiteral( "bios" ) : m_model->firmware();
    gs->insert( QStringLiteral( "firmwareType" ), firmware );
    gs->insert( QStringLiteral( "efiSystemPartition" ), QStringLiteral( "/boot/efi" ) );
}

void
NexusStorageViewStep::next()
{
    if ( m_widget->currentWidget() == m_destination && m_destination->customChosen() )
    {
        m_widget->setCurrentWidget( m_custom );
        m_custom->enter( m_destination->selectedDisks(), m_destination->encryptChosen() );
        updateNext();
    }
}

void
NexusStorageViewStep::back()
{
    if ( m_widget->currentWidget() == m_custom )
    {
        m_widget->setCurrentWidget( m_destination );
        updateNext();
    }
}

bool
NexusStorageViewStep::isNextEnabled() const
{
    if ( !m_destination->passphraseOk() )
    {
        return false;
    }
    if ( m_widget->currentWidget() == m_destination && m_destination->customChosen() )
    {
        return !m_destination->selectedDisks().isEmpty() && m_model->scanError().isEmpty();
    }
    return m_model->isValid();
}

bool
NexusStorageViewStep::isBackEnabled() const
{
    return true;
}

bool
NexusStorageViewStep::isAtBeginning() const
{
    return m_widget->currentWidget() == m_destination;
}

bool
NexusStorageViewStep::isAtEnd() const
{
    if ( m_widget->currentWidget() == m_destination )
    {
        return !m_destination->customChosen();
    }
    return true;
}

void
NexusStorageViewStep::updateNext()
{
    Q_EMIT nextStatusChanged( isNextEnabled() );
}

void
NexusStorageViewStep::onLeave()
{
    storeBootSettings();
    auto* gs = Calamares::JobQueue::instance()->globalStorage();
    gs->insert( QStringLiteral( "nexusStoragePlan" ), m_model->plan().toVariantMap() );
}

Calamares::JobList
NexusStorageViewStep::jobs() const
{
    Calamares::JobList list;
    list.append( Calamares::job_ptr( new NexusStorageJob( m_model->plan(), m_destination->passphrase() ) ) );
    return list;
}

QString
NexusStorageViewStep::prettyStatus() const
{
    const QJsonObject plan = m_model->plan();
    const QJsonObject layout = m_model->layout();
    QStringList lines;
    for ( const auto& d : plan.value( QStringLiteral( "wipe" ) ).toArray() )
    {
        const QJsonObject disk = m_model->disk( d.toString() );
        lines << tr( "<b>Erase</b> %1 (%2, %3): all data on it is deleted." )
                     .arg( d.toString(),
                           disk.value( QStringLiteral( "model" ) ).toString(),
                           StorageModel::humanSize( qint64( disk.value( QStringLiteral( "size_mib" ) ).toDouble() ) ) );
    }
    QStringList wiped;
    for ( const auto& d : plan.value( QStringLiteral( "wipe" ) ).toArray() )
    {
        wiped << d.toString();
    }
    for ( const auto& p : layout.value( QStringLiteral( "delete" ) ).toArray() )
    {
        bool onWiped = false;
        for ( const QString& d : wiped )
        {
            onWiped = onWiped || p.toString().startsWith( d );
        }
        if ( !onWiped )
        {
            lines << tr( "<b>Delete</b> %1." ).arg( p.toString() );
        }
    }
    if ( plan.value( QStringLiteral( "encrypt" ) ).toBool() )
    {
        lines << tr( "<b>Encrypted</b> with LUKS2: the passphrase is asked at every start (/boot stays "
                     "unencrypted)." );
    }
    const QJsonObject vg = layout.value( QStringLiteral( "vg" ) ).toObject();
    if ( !vg.isEmpty() )
    {
        lines << tr( "LVM volume group <b>%1</b>: %2, %3 left free." )
                     .arg( vg.value( QStringLiteral( "name" ) ).toString(),
                           StorageModel::humanSize( qint64( vg.value( QStringLiteral( "size_mib" ) ).toDouble() ) ),
                           StorageModel::humanSize( qint64( vg.value( QStringLiteral( "free_mib" ) ).toDouble() ) ) );
    }
    const QJsonArray items = plan.value( QStringLiteral( "items" ) ).toArray();
    QStringList rows;
    for ( int i = 0; i < items.size(); ++i )
    {
        const QJsonObject it = items.at( i ).toObject();
        const QString existing = it.value( QStringLiteral( "existing" ) ).toString();
        QString what;
        if ( !existing.isEmpty() )
        {
            what = it.value( QStringLiteral( "format" ) ).toBool()
                ? tr( "%1, reformatted as %2" ).arg( existing, it.value( QStringLiteral( "fs" ) ).toString() )
                : tr( "%1, existing data kept" ).arg( existing );
        }
        else
        {
            what = tr( "%1 %2, %3" )
                       .arg( StorageModel::humanSize( m_model->resolvedSize( i ) ),
                             it.value( QStringLiteral( "fs" ) ).toString(),
                             it.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" )
                                 ? tr( "logical volume" )
                                 : tr( "partition" ) );
        }
        rows << QStringLiteral( "<tr><td><b>%1</b></td><td>&nbsp;&nbsp;%2</td></tr>" )
                    .arg( it.value( QStringLiteral( "mount" ) ).toString().toHtmlEscaped(), what.toHtmlEscaped() );
    }
    return lines.join( QStringLiteral( "<br/>" ) ) + QStringLiteral( "<table>%1</table>" ).arg( rows.join( QString() ) );
}
