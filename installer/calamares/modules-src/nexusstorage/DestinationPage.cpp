/*   SPDX-License-Identifier: GPL-3.0-or-later */
#include "DestinationPage.h"

#include "StorageModel.h"

#include <QButtonGroup>
#include <QCheckBox>
#include <QLineEdit>
#include <QComboBox>
#include <QFormLayout>
#include <QHBoxLayout>
#include <QIcon>
#include <QJsonArray>
#include <QJsonObject>
#include <QLabel>
#include <QRadioButton>
#include <QScrollArea>
#include <QTimer>
#include <QToolButton>
#include <QVBoxLayout>

namespace
{
const char* const kCardStyle
    = "QToolButton { border: 2px solid palette(mid); border-radius: 10px; padding: 8px; background: palette(base); }"
      "QToolButton:hover { border-color: #4FD3CB; }"
      "QToolButton:checked { border: 3px solid #31C6BD; background: rgba(49, 198, 189, 0.12); }"
      "QToolButton:disabled { color: palette(mid); }";

QLabel*
heading( const QString& text, QWidget* parent )
{
    auto* label = new QLabel( text, parent );
    QFont f = label->font();
    f.setBold( true );
    f.setPointSizeF( f.pointSizeF() * 1.15 );
    label->setFont( f );
    return label;
}
}  // namespace

DestinationPage::DestinationPage( StorageModel* model, QWidget* parent )
    : QWidget( parent )
    , m_model( model )
{
    // The page scrolls vertically: with the encryption fields shown it is taller than the
    // installer window, and Qt squeezed it instead (the disk cards overlapped the headings and
    // the layout preview shrank to one row). The status line stays visible below.
    auto* page = new QVBoxLayout( this );
    page->setContentsMargins( 0, 0, 0, 0 );
    auto* pageScroll = new QScrollArea( this );
    pageScroll->setWidgetResizable( true );
    pageScroll->setFrameShape( QFrame::NoFrame );
    pageScroll->setHorizontalScrollBarPolicy( Qt::ScrollBarAlwaysOff );
    auto* content = new QWidget( pageScroll );
    auto* outer = new QVBoxLayout( content );
    outer->setSpacing( 12 );

    outer->addWidget( heading( tr( "Installation destination" ), this ) );
    auto* intro = new QLabel( tr( "Select the disks to install NexusOS on. Nothing is changed on any disk until "
                                  "you click <b>Install</b> on the summary." ),
                              this );
    intro->setWordWrap( true );
    outer->addWidget( intro );

    auto* scroll = new QScrollArea( this );
    scroll->setWidgetResizable( true );
    scroll->setFrameShape( QFrame::NoFrame );
    scroll->setVerticalScrollBarPolicy( Qt::ScrollBarAlwaysOff );
    scroll->setFixedHeight( 112 );  // the cards, plus a horizontal scroll bar when many disks
    auto* rowWidget = new QWidget( scroll );
    m_diskRow = new QHBoxLayout( rowWidget );
    m_diskRow->setContentsMargins( 0, 0, 0, 0 );
    m_diskRow->addStretch();
    scroll->setWidget( rowWidget );
    outer->addWidget( scroll );

    outer->addWidget( heading( tr( "Storage configuration" ), this ) );
    m_automatic = new QRadioButton( tr( "Automatic: NexusOS creates the recommended layout on the selected disks" ),
                                    this );
    m_custom = new QRadioButton( tr( "Custom: choose mount points, sizes, LVM and which existing partitions to keep" ),
                                 this );
    auto* group = new QButtonGroup( this );
    group->addButton( m_automatic );
    group->addButton( m_custom );
    m_automatic->setChecked( true );
    outer->addWidget( m_automatic );

    m_automaticOptions = new QWidget( this );
    auto* form = new QFormLayout( m_automaticOptions );
    form->setContentsMargins( 28, 0, 0, 0 );
    m_layout = new QComboBox( m_automaticOptions );
    m_layout->addItem( tr( "LVM: /boot, then a volume group with swap, / and /home (recommended)" ),
                       QStringLiteral( "lvm" ) );
    m_layout->addItem( tr( "Standard partitions: /boot, swap and /" ), QStringLiteral( "standard" ) );
    form->addRow( tr( "Layout:" ), m_layout );
    m_fs = new QComboBox( m_automaticOptions );
    m_fs->addItem( tr( "ext4" ), QStringLiteral( "ext4" ) );
    m_fs->addItem( tr( "XFS" ), QStringLiteral( "xfs" ) );
    m_fs->addItem( tr( "Btrfs" ), QStringLiteral( "btrfs" ) );
    form->addRow( tr( "File system:" ), m_fs );
    m_swap = new QComboBox( m_automaticOptions );
    form->addRow( tr( "Swap:" ), m_swap );
    m_preview = new QLabel( m_automaticOptions );
    m_preview->setWordWrap( true );
    m_preview->setTextFormat( Qt::RichText );
    form->addRow( m_preview );
    outer->addWidget( m_automaticOptions );

    outer->addWidget( m_custom );
    m_customHint = new QLabel( tr( "The next screen lists the mount points of the new installation and what is on "
                                   "the selected disks already. Add mount points, change sizes, use LVM or standard "
                                   "partitions, keep or reformat existing partitions, or delete them." ),
                               this );
    m_customHint->setWordWrap( true );
    m_customHint->setContentsMargins( 28, 0, 0, 0 );
    outer->addWidget( m_customHint );

    outer->addWidget( heading( tr( "Encryption" ), this ) );
    m_encrypt = new QCheckBox( tr( "Encrypt my data (LUKS2): you type the passphrase at every start" ), this );
    outer->addWidget( m_encrypt );
    m_passphraseBox = new QWidget( this );
    auto* pform = new QFormLayout( m_passphraseBox );
    pform->setContentsMargins( 28, 0, 0, 0 );
    m_passphrase = new QLineEdit( m_passphraseBox );
    m_passphrase->setEchoMode( QLineEdit::Password );
    m_confirm = new QLineEdit( m_passphraseBox );
    m_confirm->setEchoMode( QLineEdit::Password );
    pform->addRow( tr( "Passphrase:" ), m_passphrase );
    pform->addRow( tr( "Confirm:" ), m_confirm );
    m_passphraseHint = new QLabel( m_passphraseBox );
    m_passphraseHint->setWordWrap( true );
    pform->addRow( m_passphraseHint );
    m_passphraseBox->setVisible( false );
    outer->addWidget( m_passphraseBox );

    outer->addStretch();
    pageScroll->setWidget( content );
    page->addWidget( pageScroll, 1 );
    m_status = new QLabel( this );
    m_status->setWordWrap( true );
    m_status->setTextFormat( Qt::RichText );
    m_status->setContentsMargins( 0, 6, 0, 0 );
    page->addWidget( m_status );

    auto changed = [ this ]
    {
        m_automaticOptions->setEnabled( m_automatic->isChecked() );
        m_customHint->setEnabled( m_custom->isChecked() );
        if ( m_automatic->isChecked() )
        {
            updateAutomaticPlan();
        }
        updateStatus();
        Q_EMIT choicesChanged();
    };
    connect( m_automatic, &QRadioButton::toggled, this, changed );
    connect( m_layout, qOverload< int >( &QComboBox::currentIndexChanged ), this, changed );
    connect( m_fs, qOverload< int >( &QComboBox::currentIndexChanged ), this, changed );
    connect( m_swap, qOverload< int >( &QComboBox::currentIndexChanged ), this, changed );
    connect( m_model, &StorageModel::checked, this, &DestinationPage::updateStatus );
    connect( m_encrypt,
             &QCheckBox::toggled,
             this,
             [ this, changed, pageScroll ]( bool on )
             {
                 m_passphraseBox->setVisible( on );
                 changed();
                 if ( on )
                 {
                     // show the new fields (after the layout has grown) and type into the first
                     QTimer::singleShot( 0,
                                         this,
                                         [ this, pageScroll ]
                                         {
                                             pageScroll->ensureWidgetVisible( m_passphraseBox );
                                             m_passphrase->setFocus();
                                         } );
                 }
             } );
    auto passphraseChanged = [ this ]
    {
        const QString p = m_passphrase->text();
        QString hint;
        if ( p.size() < 8 )
        {
            hint = tr( "At least 8 characters; a few unrelated words make a strong, memorable passphrase." );
        }
        else if ( m_confirm->text() != p )
        {
            hint = tr( "The passphrases do not match." );
        }
        else
        {
            hint = tr( "Keep it safe: without the passphrase the data cannot be recovered." );
        }
        m_passphraseHint->setText( hint );
        updateStatus();
        Q_EMIT choicesChanged();
    };
    connect( m_passphrase, &QLineEdit::textChanged, this, passphraseChanged );
    connect( m_confirm, &QLineEdit::textChanged, this, passphraseChanged );
    passphraseChanged();
    m_customHint->setEnabled( false );
}

QString
DestinationPage::diskText( const QJsonObject& disk ) const
{
    const qint64 size = qint64( disk.value( QStringLiteral( "size_mib" ) ).toDouble() );
    const QJsonArray parts = disk.value( QStringLiteral( "partitions" ) ).toArray();
    QString content;
    if ( disk.value( QStringLiteral( "live" ) ).toBool() )
    {
        content = tr( "Live system" );
    }
    else if ( parts.isEmpty() )
    {
        content = tr( "Empty" );
    }
    else
    {
        QStringList kinds;
        for ( const auto& p : parts )
        {
            QString fs = p.toObject().value( QStringLiteral( "fstype" ) ).toString();
            if ( fs == QStringLiteral( "LVM2_member" ) )
            {
                fs = QStringLiteral( "LVM" );
            }
            if ( !fs.isEmpty() && !kinds.contains( fs ) )
            {
                kinds << fs;
            }
        }
        content = tr( "%n partition(s)", nullptr, parts.size() )
            + ( kinds.isEmpty() ? QString() : QStringLiteral( ": " ) + kinds.mid( 0, 3 ).join( QStringLiteral( ", " ) ) );
    }
    return QStringLiteral( "%1\n%2\n%3\n%4" )
        .arg( StorageModel::humanSize( size ),
              disk.value( QStringLiteral( "model" ) ).toString().left( 22 ),
              disk.value( QStringLiteral( "path" ) ).toString(),
              content );
}

void
DestinationPage::refreshDisks()
{
    const QStringList previous = selectedDisks();
    for ( QToolButton* b : m_diskButtons )
    {
        m_diskRow->removeWidget( b );
        b->deleteLater();
    }
    m_diskButtons.clear();

    const QJsonArray disks = m_model->scan().value( QStringLiteral( "disks" ) ).toArray();
    int usable = 0;
    for ( const auto& d : disks )
    {
        const QJsonObject disk = d.toObject();
        auto* b = new QToolButton( this );
        b->setCheckable( true );
        // icon beside the text: compact enough that the whole page (with Encryption) fits the
        // installer window without scrolling
        b->setToolButtonStyle( Qt::ToolButtonTextBesideIcon );
        b->setIcon( QIcon::fromTheme( disk.value( QStringLiteral( "removable" ) ).toBool()
                                          ? QStringLiteral( "drive-removable-media" )
                                          : QStringLiteral( "drive-harddisk" ) ) );
        b->setIconSize( QSize( 40, 40 ) );
        b->setText( diskText( disk ) );
        b->setMinimumSize( 220, 92 );
        b->setStyleSheet( QString::fromLatin1( kCardStyle ) );
        b->setProperty( "path", disk.value( QStringLiteral( "path" ) ).toString() );
        const bool live = disk.value( QStringLiteral( "live" ) ).toBool();
        b->setEnabled( !live );
        b->setToolTip( live ? tr( "This disk holds the running live system." )
                            : tr( "Click to select or deselect %1." ).arg( disk.value( QStringLiteral( "path" ) ).toString() ) );
        if ( !live )
        {
            ++usable;
        }
        connect( b,
                 &QToolButton::toggled,
                 this,
                 [ this ]
                 {
                     if ( m_automatic->isChecked() )
                     {
                         updateAutomaticPlan();
                     }
                     updateStatus();
                     Q_EMIT choicesChanged();
                 } );
        m_diskRow->insertWidget( m_diskRow->count() - 1, b );
        m_diskButtons << b;
    }
    // keep the previous choice; otherwise preselect the only usable disk
    for ( QToolButton* b : m_diskButtons )
    {
        const bool select = previous.contains( b->property( "path" ).toString() )
            || ( previous.isEmpty() && usable == 1 && b->isEnabled() );
        if ( select )
        {
            b->blockSignals( true );
            b->setChecked( true );
            b->blockSignals( false );
        }
    }

    m_swap->blockSignals( true );
    m_swap->clear();
    const qint64 ram = m_model->ramMib();
    const qint64 swap = qMin< qint64 >( 16, qMax< qint64 >( 1, ( ram + 1023 ) / 1024 ) );
    m_swap->addItem( tr( "Like the memory (%1 GiB)" ).arg( swap ), -1 );
    m_swap->addItem( tr( "None" ), 0 );
    m_swap->blockSignals( false );

    if ( m_automatic->isChecked() )
    {
        updateAutomaticPlan();
    }
    updateStatus();
}

QStringList
DestinationPage::selectedDisks() const
{
    QStringList list;
    for ( const QToolButton* b : m_diskButtons )
    {
        if ( b->isChecked() )
        {
            list << b->property( "path" ).toString();
        }
    }
    return list;
}

bool
DestinationPage::customChosen() const
{
    return m_custom->isChecked();
}

bool
DestinationPage::encryptChosen() const
{
    return m_encrypt->isChecked();
}

bool
DestinationPage::passphraseOk() const
{
    return !encryptChosen() || ( m_passphrase->text().size() >= 8 && m_passphrase->text() == m_confirm->text() );
}

QString
DestinationPage::passphrase() const
{
    return encryptChosen() ? m_passphrase->text() : QString();
}

void
DestinationPage::updateAutomaticPlan()
{
    m_autoError.clear();
    const QStringList disks = selectedDisks();
    if ( disks.isEmpty() || m_model->scan().isEmpty() )
    {
        m_preview->clear();
        m_model->setPlan( {} );
        return;
    }
    const QString mode = m_layout->currentData().toString();
    const QStringList useDisks = mode == QStringLiteral( "lvm" ) ? disks : QStringList { disks.first() };
    QJsonObject plan = m_model->automaticPlan( mode, useDisks, m_fs->currentData().toString(),
                                               m_swap->currentData().toInt(), encryptChosen(), &m_autoError );
    if ( plan.isEmpty() )
    {
        m_preview->setText( QStringLiteral( "<span style='color:#C0392B'>%1</span>" ).arg( m_autoError.toHtmlEscaped() ) );
        m_model->setPlan( {} );
        return;
    }
    // what the automatic layout gives, item by item
    QStringList rows;
    const QJsonArray items = plan.value( QStringLiteral( "items" ) ).toArray();
    for ( const auto& v : items )
    {
        const QJsonObject it = v.toObject();
        const QJsonValue size = it.value( QStringLiteral( "size_mib" ) );
        const QString sizeText = size.isNull() ? tr( "the rest" ) : StorageModel::humanSize( qint64( size.toDouble() ) );
        const bool lvm = it.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" );
        rows << QStringLiteral( "<tr><td><b>%1</b></td><td>&nbsp;&nbsp;%2</td><td>&nbsp;&nbsp;%3</td><td>&nbsp;&nbsp;%4</td></tr>" )
                    .arg( it.value( QStringLiteral( "mount" ) ).toString().toHtmlEscaped(),
                          sizeText,
                          it.value( QStringLiteral( "fs" ) ).toString(),
                          lvm ? tr( "LVM volume in <i>nexus</i>" ) : tr( "partition" ) );
    }
    QString extra;
    if ( m_layout->currentData().toString() == QStringLiteral( "lvm" ) )
    {
        extra = tr( "About 10 % of the volume group stays free for snapshots or more volumes later." );
    }
    if ( encryptChosen() )
    {
        extra += ( extra.isEmpty() ? QString() : QStringLiteral( " " ) )
            + ( mode == QStringLiteral( "lvm" )
                    ? tr( "The volume group is encrypted (one passphrase for /, /home and swap); /boot is not." )
                    : tr( "/ is encrypted and swap is a file in it; /boot is not." ) );
    }
    if ( disks.size() > 1 && mode == QStringLiteral( "standard" ) )
    {
        extra = tr( "Standard partitions use only %1; select LVM to use all selected disks." ).arg( disks.first() );
    }
    m_preview->setText( QStringLiteral( "<table>%1</table>%2" )
                            .arg( rows.join( QString() ),
                                  extra.isEmpty() ? QString() : QStringLiteral( "<br/><i>%1</i>" ).arg( extra ) ) );
    m_model->setPlan( plan );
}

void
DestinationPage::updateStatus()
{
    const QStringList disks = selectedDisks();
    QString text;
    if ( !m_model->scanError().isEmpty() )
    {
        text = QStringLiteral( "<span style='color:#C0392B'>%1</span>" )
                   .arg( tr( "The disks could not be read: %1" ).arg( m_model->scanError().toHtmlEscaped() ) );
    }
    else if ( disks.isEmpty() )
    {
        text = tr( "Select at least one disk." );
    }
    else if ( !passphraseOk() )
    {
        text = tr( "Enter the encryption passphrase twice (at least 8 characters)." );
    }
    else if ( m_custom->isChecked() )
    {
        text = tr( "Selected: %1. Click <b>Next</b> to set up the partitions." ).arg( disks.join( QStringLiteral( ", " ) ) );
    }
    else if ( !m_autoError.isEmpty() )
    {
        text = QString();
    }
    else
    {
        QStringList problems = m_model->errors();
        if ( !problems.isEmpty() )
        {
            for ( QString& p : problems )
            {
                p = p.toHtmlEscaped();
            }
            text = QStringLiteral( "<span style='color:#C0392B'>%1</span>" ).arg( problems.join( QStringLiteral( "<br/>" ) ) );
        }
        else
        {
            const QString mode = m_layout->currentData().toString();
            const QStringList erased = mode == QStringLiteral( "lvm" ) ? disks : QStringList { disks.first() };
            text = QStringLiteral( "<span style='color:#C0392B'><b>%1</b></span>" )
                       .arg( tr( "All data on %1 will be deleted when the installation starts." )
                                 .arg( erased.join( QStringLiteral( ", " ) ) ) );
        }
    }
    m_status->setText( text );
}
