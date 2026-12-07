/*   SPDX-License-Identifier: GPL-3.0-or-later */
#include "CustomPage.h"

#include "StorageModel.h"

#include <QCheckBox>
#include <QComboBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDoubleSpinBox>
#include <QFormLayout>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QInputDialog>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QMessageBox>
#include <QPushButton>
#include <QRegularExpression>
#include <QPalette>
#include <QSignalBlocker>
#include <QSpinBox>
#include <QSplitter>
#include <QStackedWidget>
#include <QToolButton>
#include <QTreeWidget>
#include <QVBoxLayout>

namespace
{
enum Roles
{
    KindRole = Qt::UserRole,  // "item", "existing" or "" (group headings)
    IndexRole,  // plan item index
    PathRole  // existing device path
};

const QStringList kMountSuggestions { QStringLiteral( "/" ),
                                      QStringLiteral( "/home" ),
                                      QStringLiteral( "/boot" ),
                                      QStringLiteral( "/boot/efi" ),
                                      QStringLiteral( "swap" ),
                                      QStringLiteral( "/var" ),
                                      QStringLiteral( "/var/lib/docker" ),
                                      QStringLiteral( "/var/lib/libvirt" ),
                                      QStringLiteral( "/var/log" ),
                                      QStringLiteral( "/opt" ),
                                      QStringLiteral( "/srv" ),
                                      QStringLiteral( "/tmp" ),
                                      QStringLiteral( "/data" ) };

QLabel*
spaceTile( const QString& color, QWidget* parent )
{
    auto* label = new QLabel( parent );
    label->setTextFormat( Qt::RichText );
    label->setAlignment( Qt::AlignLeft | Qt::AlignVCenter );
    label->setMinimumHeight( 56 );
    label->setStyleSheet( QStringLiteral( "QLabel { background: %1; color: white; border-radius: 8px; padding: 6px 12px; }" )
                              .arg( color ) );
    return label;
}

QString
tileText( const QString& caption, qint64 mib )
{
    return QStringLiteral( "<span style='font-size:8pt; letter-spacing:1px'>%1</span><br/>"
                           "<span style='font-size:15pt; font-weight:600'>%2</span>" )
        .arg( caption, StorageModel::humanSize( mib ) );
}

/// Size in MiB from a JSON number (sizes are integers in the plan).
qint64
mibOf( const QJsonValue& v )
{
    return qint64( v.toDouble() );
}
}  // namespace

CustomPage::CustomPage( StorageModel* model, QWidget* parent )
    : QWidget( parent )
    , m_model( model )
{
    auto* outer = new QVBoxLayout( this );
    auto* title = new QLabel( tr( "Custom partitioning" ), this );
    QFont tf = title->font();
    tf.setBold( true );
    tf.setPointSizeF( tf.pointSizeF() * 1.15 );
    title->setFont( tf );
    outer->addWidget( title );

    auto* splitter = new QSplitter( Qt::Horizontal, this );
    outer->addWidget( splitter, 1 );

    // ---------------------------------------------------------------- left: mount points
    auto* left = new QWidget( splitter );
    auto* leftLayout = new QVBoxLayout( left );
    leftLayout->setContentsMargins( 0, 0, 0, 0 );
    m_tree = new QTreeWidget( left );
    m_tree->setColumnCount( 3 );
    m_tree->setHeaderLabels( { tr( "Mount point / device" ), tr( "Size" ), tr( "Type" ) } );
    m_tree->header()->setSectionResizeMode( 0, QHeaderView::Stretch );
    m_tree->header()->setSectionResizeMode( 1, QHeaderView::ResizeToContents );
    m_tree->header()->setSectionResizeMode( 2, QHeaderView::ResizeToContents );
    m_tree->setRootIsDecorated( true );
    m_tree->setUniformRowHeights( true );
    leftLayout->addWidget( m_tree, 1 );

    auto* buttons = new QHBoxLayout;
    auto* add = new QToolButton( left );
    add->setText( QStringLiteral( "+" ) );
    add->setToolTip( tr( "Add a mount point" ) );
    auto* remove = new QToolButton( left );
    remove->setText( QStringLiteral( "−" ) );
    remove->setToolTip( tr( "Remove the selected mount point, or delete the selected existing partition" ) );
    for ( QToolButton* b : { add, remove } )
    {
        QFont f = b->font();
        f.setPointSizeF( f.pointSizeF() * 1.4 );
        f.setBold( true );
        b->setFont( f );
        b->setMinimumSize( 36, 32 );
    }
    auto* autoButton = new QToolButton( left );
    autoButton->setText( tr( "Create automatically" ) );
    autoButton->setPopupMode( QToolButton::InstantPopup );
    auto* autoMenu = new QMenu( autoButton );
    autoMenu->addAction( tr( "LVM: /boot, volume group with swap, / and /home" ),
                         this,
                         [ this ] { createAutomatically( QStringLiteral( "lvm" ) ); } );
    autoMenu->addAction( tr( "Standard partitions: /boot, swap and /" ),
                         this,
                         [ this ] { createAutomatically( QStringLiteral( "standard" ) ); } );
    autoButton->setMenu( autoMenu );
    auto* more = new QToolButton( left );
    more->setText( tr( "More" ) );
    more->setPopupMode( QToolButton::InstantPopup );
    auto* moreMenu = new QMenu( more );
    moreMenu->addAction( tr( "Erase the selected disks…" ), this, &CustomPage::eraseDisks );
    moreMenu->addAction( tr( "Volume group settings…" ), this, &CustomPage::modifyVolumeGroup );
    moreMenu->addAction( tr( "Rescan disks" ),
                         this,
                         [ this ]
                         {
                             m_model->rescan();
                             rebuildTree();
                         } );
    moreMenu->addSeparator();
    moreMenu->addAction( tr( "Reset all" ), this, &CustomPage::resetAll );
    more->setMenu( moreMenu );
    buttons->addWidget( add );
    buttons->addWidget( remove );
    buttons->addStretch();
    buttons->addWidget( autoButton );
    buttons->addWidget( more );
    leftLayout->addLayout( buttons );

    auto* tiles = new QHBoxLayout;
    m_available = spaceTile( QStringLiteral( "#1F9E96" ), left );
    m_total = spaceTile( QStringLiteral( "#10213A" ), left );
    tiles->addWidget( m_available, 1 );
    tiles->addWidget( m_total, 1 );
    leftLayout->addLayout( tiles );

    // ---------------------------------------------------------------- right: details
    m_details = new QStackedWidget( splitter );

    auto* empty = new QLabel( tr( "Select a mount point or a partition on the left.<br/><br/>"
                                  "Use <b>+</b> to add mount points such as /home, /var or /var/lib/docker, or "
                                  "<b>Create automatically</b> to start from the recommended layout. Existing "
                                  "partitions and logical volumes can be kept, reused with a mount point, "
                                  "reformatted or deleted." ),
                              m_details );
    empty->setWordWrap( true );
    empty->setAlignment( Qt::AlignTop | Qt::AlignLeft );
    empty->setMargin( 12 );
    m_details->addWidget( empty );

    m_itemPage = new QWidget( m_details );
    auto* form = new QFormLayout( m_itemPage );
    form->setFieldGrowthPolicy( QFormLayout::AllNonFixedFieldsGrow );
    m_mount = new QComboBox( m_itemPage );
    m_mount->setEditable( true );
    m_mount->addItems( kMountSuggestions );
    form->addRow( tr( "Mount point:" ), m_mount );
    auto* sizeRow = new QWidget( m_itemPage );
    auto* sizeLayout = new QHBoxLayout( sizeRow );
    sizeLayout->setContentsMargins( 0, 0, 0, 0 );
    m_size = new QDoubleSpinBox( sizeRow );
    m_size->setDecimals( 1 );
    m_size->setRange( 0.1, 1048576.0 );
    m_size->setSuffix( tr( " GiB" ) );
    m_rest = new QCheckBox( tr( "Use the remaining space" ), sizeRow );
    sizeLayout->addWidget( m_size, 1 );
    sizeLayout->addWidget( m_rest );
    form->addRow( tr( "Desired capacity:" ), sizeRow );
    m_sizeNote = new QLabel( m_itemPage );
    m_sizeNote->setWordWrap( true );
    {
        QPalette pal = m_sizeNote->palette();  // a quieter hint colour
        pal.setColor( QPalette::WindowText, pal.color( QPalette::PlaceholderText ) );
        m_sizeNote->setPalette( pal );
    }
    form->addRow( QString(), m_sizeNote );
    m_type = new QComboBox( m_itemPage );
    m_type->addItem( tr( "LVM (logical volume)" ), QStringLiteral( "lvm" ) );
    m_type->addItem( tr( "Standard partition" ), QStringLiteral( "partition" ) );
    form->addRow( tr( "Device type:" ), m_type );
    m_fs = new QComboBox( m_itemPage );
    for ( const auto& fs : { QStringLiteral( "ext4" ), QStringLiteral( "xfs" ), QStringLiteral( "btrfs" ),
                             QStringLiteral( "vfat" ), QStringLiteral( "swap" ) } )
    {
        m_fs->addItem( fs, fs );
    }
    form->addRow( tr( "File system:" ), m_fs );
    auto* vgRow = new QWidget( m_itemPage );
    auto* vgLayout = new QHBoxLayout( vgRow );
    vgLayout->setContentsMargins( 0, 0, 0, 0 );
    m_vgLabel = new QLabel( vgRow );
    m_vgModify = new QPushButton( tr( "Modify…" ), vgRow );
    vgLayout->addWidget( m_vgLabel, 1 );
    vgLayout->addWidget( m_vgModify );
    form->addRow( tr( "Volume group:" ), vgRow );
    m_name = new QLineEdit( m_itemPage );
    m_name->setPlaceholderText( tr( "from the mount point" ) );
    form->addRow( tr( "Name:" ), m_name );
    m_label = new QLineEdit( m_itemPage );
    m_label->setPlaceholderText( tr( "optional" ) );
    form->addRow( tr( "Label:" ), m_label );
    m_reuseLabel = new QLabel( m_itemPage );
    m_reuseLabel->setWordWrap( true );
    form->addRow( tr( "Device:" ), m_reuseLabel );
    m_reformat = new QCheckBox( tr( "Reformat (erases its data)" ), m_itemPage );
    form->addRow( QString(), m_reformat );
    m_newOnly = { m_type, form->labelForField( m_type ) };
    m_lvmOnly = { vgRow, m_name, form->labelForField( vgRow ), form->labelForField( m_name ) };
    m_details->addWidget( m_itemPage );

    m_existingPage = new QWidget( m_details );
    auto* existingLayout = new QVBoxLayout( m_existingPage );
    m_existingInfo = new QLabel( m_existingPage );
    m_existingInfo->setWordWrap( true );
    m_existingInfo->setTextFormat( Qt::RichText );
    existingLayout->addWidget( m_existingInfo );
    m_useButton = new QPushButton( tr( "Use as a mount point…" ), m_existingPage );
    m_deleteButton = new QPushButton( m_existingPage );
    existingLayout->addWidget( m_useButton );
    existingLayout->addWidget( m_deleteButton );
    existingLayout->addStretch();
    m_details->addWidget( m_existingPage );

    splitter->setStretchFactor( 0, 3 );
    splitter->setStretchFactor( 1, 2 );

    m_status = new QLabel( this );
    m_status->setWordWrap( true );
    m_status->setTextFormat( Qt::RichText );
    outer->addWidget( m_status );

    // ---------------------------------------------------------------- behaviour
    connect( add, &QToolButton::clicked, this, &CustomPage::addMountPoint );
    connect( remove, &QToolButton::clicked, this, &CustomPage::removeSelected );
    connect( m_tree, &QTreeWidget::currentItemChanged, this, &CustomPage::showDetails );
    connect( m_model, &StorageModel::checked, this, &CustomPage::updateFromCheck );
    connect( m_vgModify, &QPushButton::clicked, this, &CustomPage::modifyVolumeGroup );
    connect( m_useButton, &QPushButton::clicked, this, &CustomPage::useExisting );
    connect( m_deleteButton, &QPushButton::clicked, this, &CustomPage::toggleDeleteExisting );
    auto commit = [ this ]
    {
        if ( !m_loading )
        {
            commitItem();
        }
    };
    connect( m_mount->lineEdit(), &QLineEdit::editingFinished, this, commit );
    connect( m_mount, qOverload< int >( &QComboBox::activated ), this, commit );
    connect( m_size, &QDoubleSpinBox::editingFinished, this, commit );
    connect( m_rest, &QCheckBox::toggled, this, commit );
    connect( m_type, qOverload< int >( &QComboBox::activated ), this, commit );
    connect( m_fs, qOverload< int >( &QComboBox::activated ), this, commit );
    connect( m_name, &QLineEdit::editingFinished, this, commit );
    connect( m_label, &QLineEdit::editingFinished, this, commit );
    connect( m_reformat, &QCheckBox::toggled, this, commit );
}

// ==================================================================== plan helpers
QJsonObject
CustomPage::plan() const
{
    return m_model->plan();
}

QJsonArray
CustomPage::items() const
{
    return plan().value( QStringLiteral( "items" ) ).toArray();
}

QStringList
CustomPage::listOf( const char* key ) const
{
    QStringList list;
    for ( const auto& v : plan().value( QLatin1String( key ) ).toArray() )
    {
        list << v.toString();
    }
    return list;
}

bool
CustomPage::isDeleted( const QString& path ) const
{
    if ( listOf( "delete" ).contains( path ) )
    {
        return true;
    }
    const QStringList wiped = listOf( "wipe" );
    for ( const QString& d : wiped )
    {
        if ( path.startsWith( d ) )
        {
            return true;
        }
    }
    // logical volumes of a removed group, or of a group living on an erased disk
    for ( const auto& v : m_model->volumeGroups() )
    {
        const QJsonObject vg = v.toObject();
        bool gone = listOf( "delete_vgs" ).contains( vg.value( QStringLiteral( "name" ) ).toString() );
        for ( const auto& pv : vg.value( QStringLiteral( "pvs" ) ).toArray() )
        {
            gone = gone || wiped.contains( pv.toObject().value( QStringLiteral( "disk" ) ).toString() );
        }
        if ( gone )
        {
            for ( const auto& lv : vg.value( QStringLiteral( "lvs" ) ).toArray() )
            {
                if ( lv.toObject().value( QStringLiteral( "path" ) ).toString() == path )
                {
                    return true;
                }
            }
        }
    }
    return false;
}

int
CustomPage::itemUsing( const QString& existingPath ) const
{
    const QJsonArray list = items();
    for ( int i = 0; i < list.size(); ++i )
    {
        if ( list.at( i ).toObject().value( QStringLiteral( "existing" ) ).toString() == existingPath )
        {
            return i;
        }
    }
    return -1;
}

QString
CustomPage::defaultFs() const
{
    for ( const auto& v : items() )
    {
        const QJsonObject it = v.toObject();
        if ( it.value( QStringLiteral( "mount" ) ).toString() == QStringLiteral( "/" ) )
        {
            return it.value( QStringLiteral( "fs" ) ).toString( QStringLiteral( "ext4" ) );
        }
    }
    return QStringLiteral( "ext4" );
}

QJsonObject
CustomPage::newItem( const QString& mount, qint64 sizeMib, bool lvm ) const
{
    QJsonObject it;
    it[ QStringLiteral( "mount" ) ] = mount;
    const bool boot = mount == QStringLiteral( "/boot" ) || mount == QStringLiteral( "/boot/efi" );
    it[ QStringLiteral( "type" ) ] = ( lvm && !boot ) ? QStringLiteral( "lvm" ) : QStringLiteral( "partition" );
    it[ QStringLiteral( "size_mib" ) ] = sizeMib > 0 ? QJsonValue( double( sizeMib ) ) : QJsonValue();
    QString fs = defaultFs();
    if ( mount == QStringLiteral( "swap" ) )
    {
        fs = QStringLiteral( "swap" );
    }
    else if ( mount == QStringLiteral( "/boot/efi" ) )
    {
        fs = QStringLiteral( "vfat" );
    }
    else if ( mount == QStringLiteral( "/boot" ) || fs == QStringLiteral( "vfat" ) || fs == QStringLiteral( "swap" ) )
    {
        fs = QStringLiteral( "ext4" );
    }
    it[ QStringLiteral( "fs" ) ] = fs;
    it[ QStringLiteral( "name" ) ] = QString();
    it[ QStringLiteral( "label" ) ] = QString();
    return it;
}

void
CustomPage::setPlan( const QJsonObject& plan, int selectItem, const QString& selectExisting )
{
    m_currentItem = selectItem;
    m_currentExisting = selectExisting;
    m_notice.clear();  // a note about the previous change does not apply any more
    m_model->setPlan( plan );
    rebuildTree();
}

// ==================================================================== entering the page
void
CustomPage::enter( const QStringList& disks, bool encrypt )
{
    m_encrypt = encrypt;
    const QJsonObject current = plan();
    QStringList planned;
    for ( const auto& v : current.value( QStringLiteral( "disks" ) ).toArray() )
    {
        planned << v.toString();
    }
    const bool custom = current.value( QStringLiteral( "mode" ) ).toString() == QStringLiteral( "custom" );
    m_disks = disks;
    if ( custom && planned == disks )
    {
        QJsonObject keep = current;  // coming back: keep what the user did
        keep[ QStringLiteral( "encrypt" ) ] = encrypt;
        setPlan( keep, m_currentItem, m_currentExisting );
        return;
    }
    // A new custom plan on these disks: start from the automatic plan (it is all editable) when the
    // disks are empty, otherwise from nothing, so existing data is only removed on request.
    bool empty = true;
    for ( const QString& d : disks )
    {
        empty = empty && m_model->disk( d ).value( QStringLiteral( "partitions" ) ).toArray().isEmpty();
    }
    QJsonObject fresh;
    if ( empty )
    {
        QString error;
        fresh = m_model->automaticPlan( QStringLiteral( "lvm" ), disks, QStringLiteral( "ext4" ), -1, encrypt, &error );
    }
    if ( fresh.isEmpty() )
    {
        fresh[ QStringLiteral( "version" ) ] = 1;
        fresh[ QStringLiteral( "firmware" ) ] = m_model->firmware();
        fresh[ QStringLiteral( "wipe" ) ] = QJsonArray();
        fresh[ QStringLiteral( "delete" ) ] = QJsonArray();
        fresh[ QStringLiteral( "delete_vgs" ) ] = QJsonArray();
        QJsonObject vg;
        vg[ QStringLiteral( "name" ) ] = QStringLiteral( "nexus" );
        vg[ QStringLiteral( "existing" ) ] = false;
        vg[ QStringLiteral( "free_percent" ) ] = 0;
        fresh[ QStringLiteral( "vg" ) ] = vg;
        fresh[ QStringLiteral( "items" ) ] = QJsonArray();
    }
    fresh[ QStringLiteral( "disks" ) ] = QJsonArray::fromStringList( disks );
    fresh[ QStringLiteral( "mode" ) ] = QStringLiteral( "custom" );
    fresh[ QStringLiteral( "encrypt" ) ] = encrypt;
    setPlan( fresh );
}

// ==================================================================== tree
QString
CustomPage::itemDescription( const QJsonObject& it ) const
{
    const QString fs = it.value( QStringLiteral( "fs" ) ).toString();
    const QString existing = it.value( QStringLiteral( "existing" ) ).toString();
    if ( !existing.isEmpty() )
    {
        return it.value( QStringLiteral( "format" ) ).toBool() ? tr( "%1, reformat %2" ).arg( existing, fs )
                                                                : tr( "%1, keep data" ).arg( existing );
    }
    if ( it.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" ) )
    {
        QString name = it.value( QStringLiteral( "name" ) ).toString();
        if ( name.isEmpty() )
        {
            name = it.value( QStringLiteral( "mount" ) ).toString() == QStringLiteral( "/" ) ? QStringLiteral( "root" )
                                                                                             : QStringLiteral( "…" );
        }
        const QString vg = plan().value( QStringLiteral( "vg" ) ).toObject().value( QStringLiteral( "name" ) ).toString();
        return tr( "LVM %1/%2, %3" ).arg( vg, name, fs );
    }
    return tr( "partition, %1" ).arg( fs );
}

void
CustomPage::rebuildTree()
{
    m_loading = true;
    m_tree->clear();
    QTreeWidgetItem* select = nullptr;
    QFont bold = m_tree->font();
    bold.setBold( true );

    auto* fresh = new QTreeWidgetItem( m_tree, { tr( "New NexusOS installation" ) } );
    fresh->setFont( 0, bold );
    fresh->setFirstColumnSpanned( true );
    fresh->setFlags( Qt::ItemIsEnabled );
    const QJsonArray list = items();
    for ( int i = 0; i < list.size(); ++i )
    {
        const QJsonObject it = list.at( i ).toObject();
        auto* row = new QTreeWidgetItem( fresh );
        row->setText( 0, it.value( QStringLiteral( "mount" ) ).toString() );
        row->setText( 2, itemDescription( it ) );
        row->setData( 0, KindRole, QStringLiteral( "item" ) );
        row->setData( 0, IndexRole, i );
        if ( i == m_currentItem )
        {
            select = row;
        }
    }
    if ( list.isEmpty() )
    {
        auto* hint = new QTreeWidgetItem( fresh, { tr( "No mount points yet: use + or Create automatically" ) } );
        hint->setFirstColumnSpanned( true );
        hint->setFlags( Qt::ItemIsEnabled );
        hint->setForeground( 0, palette().brush( QPalette::Disabled, QPalette::Text ) );
    }

    auto addExisting = [ & ]( QTreeWidgetItem* parent, const QJsonObject& dev, const QString& path )
    {
        auto* row = new QTreeWidgetItem( parent );
        row->setText( 0, path );
        row->setText( 1, StorageModel::humanSize( mibOf( dev.value( QStringLiteral( "size_mib" ) ) ) ) );
        QString fs = dev.value( QStringLiteral( "fstype" ) ).toString();
        const QString label = dev.value( QStringLiteral( "label" ) ).toString();
        QString state = fs.isEmpty() ? tr( "no file system" ) : fs;
        if ( !label.isEmpty() )
        {
            state += QStringLiteral( " · " ) + label;
        }
        const int user = itemUsing( path );
        if ( isDeleted( path ) )
        {
            state = tr( "will be deleted" );
            QFont f = row->font( 0 );
            f.setStrikeOut( true );
            row->setFont( 0, f );
            row->setForeground( 0, palette().brush( QPalette::Disabled, QPalette::Text ) );
        }
        else if ( user >= 0 )
        {
            state = tr( "used as %1" ).arg( list.at( user ).toObject().value( QStringLiteral( "mount" ) ).toString() );
        }
        row->setText( 2, state );
        row->setData( 0, KindRole, QStringLiteral( "existing" ) );
        row->setData( 0, PathRole, path );
        if ( path == m_currentExisting )
        {
            select = row;
        }
    };
    for ( const QString& d : m_disks )
    {
        const QJsonObject disk = m_model->disk( d );
        if ( disk.isEmpty() )
        {
            continue;
        }
        const bool wiped = listOf( "wipe" ).contains( d );
        auto* group = new QTreeWidgetItem( m_tree,
                                           { wiped ? tr( "%1 (%2) — will be erased" )
                                                         .arg( d, disk.value( QStringLiteral( "model" ) ).toString() )
                                                   : tr( "Existing on %1 (%2)" )
                                                         .arg( d, disk.value( QStringLiteral( "model" ) ).toString() ) } );
        group->setFont( 0, bold );
        group->setFirstColumnSpanned( true );
        group->setFlags( Qt::ItemIsEnabled );
        const QJsonArray parts = disk.value( QStringLiteral( "partitions" ) ).toArray();
        for ( const auto& p : parts )
        {
            const QJsonObject part = p.toObject();
            addExisting( group, part, part.value( QStringLiteral( "path" ) ).toString() );
        }
        if ( parts.isEmpty() )
        {
            auto* none = new QTreeWidgetItem( group, { tr( "empty disk" ) } );
            none->setFlags( Qt::ItemIsEnabled );
        }
    }
    for ( const auto& v : m_model->volumeGroups() )
    {
        const QJsonObject vg = v.toObject();
        bool onSelected = false;
        for ( const auto& pv : vg.value( QStringLiteral( "pvs" ) ).toArray() )
        {
            onSelected = onSelected || m_disks.contains( pv.toObject().value( QStringLiteral( "disk" ) ).toString() );
        }
        if ( !onSelected )
        {
            continue;
        }
        const QString name = vg.value( QStringLiteral( "name" ) ).toString();
        const bool gone = listOf( "delete_vgs" ).contains( name );
        auto* group = new QTreeWidgetItem(
            m_tree,
            { gone ? tr( "Volume group %1 — will be removed" ).arg( name )
                   : tr( "Volume group %1 (%2 free)" )
                         .arg( name, StorageModel::humanSize( mibOf( vg.value( QStringLiteral( "free_mib" ) ) ) ) ) } );
        group->setFont( 0, bold );
        group->setFirstColumnSpanned( true );
        group->setFlags( Qt::ItemIsEnabled );
        for ( const auto& lv : vg.value( QStringLiteral( "lvs" ) ).toArray() )
        {
            const QJsonObject o = lv.toObject();
            addExisting( group, o, o.value( QStringLiteral( "path" ) ).toString() );
        }
    }
    m_tree->expandAll();
    m_loading = false;
    if ( select )
    {
        m_tree->setCurrentItem( select );
    }
    showDetails();
    updateFromCheck();
}

void
CustomPage::updateFromCheck()
{
    // sizes as placed by the engine (also for "the rest")
    const QJsonArray list = items();
    QTreeWidgetItem* fresh = m_tree->topLevelItem( 0 );
    for ( int c = 0; fresh && c < fresh->childCount(); ++c )
    {
        QTreeWidgetItem* row = fresh->child( c );
        if ( row->data( 0, KindRole ).toString() != QStringLiteral( "item" ) )
        {
            continue;
        }
        const int index = row->data( 0, IndexRole ).toInt();
        const QJsonObject it = list.at( index ).toObject();
        qint64 size = m_model->resolvedSize( index );
        const qint64 lvSize = existingLvSize( it.value( QStringLiteral( "existing" ) ).toString() );
        if ( lvSize >= 0 )
        {
            size = it.value( QStringLiteral( "size_mib" ) ).isNull() ? lvSize : mibOf( it.value( QStringLiteral( "size_mib" ) ) );
        }
        else if ( !it.value( QStringLiteral( "existing" ) ).toString().isEmpty() )
        {
            for ( const QString& d : m_disks )
            {
                for ( const auto& p : m_model->disk( d ).value( QStringLiteral( "partitions" ) ).toArray() )
                {
                    if ( p.toObject().value( QStringLiteral( "path" ) ) == it.value( QStringLiteral( "existing" ) ) )
                    {
                        size = mibOf( p.toObject().value( QStringLiteral( "size_mib" ) ) );
                    }
                }
            }
        }
        else if ( size < 0 && !it.value( QStringLiteral( "size_mib" ) ).isNull() )
        {
            size = mibOf( it.value( QStringLiteral( "size_mib" ) ) );
        }
        row->setText( 1, StorageModel::humanSize( size ) );
    }

    const QJsonObject layout = m_model->layout();
    qint64 available = 0;
    for ( const auto& v : layout.value( QStringLiteral( "free_disk_mib" ) ).toObject() )
    {
        available += mibOf( v );
    }
    const QJsonObject vg = layout.value( QStringLiteral( "vg" ) ).toObject();
    available += mibOf( vg.value( QStringLiteral( "free_mib" ) ) );
    m_available->setText( tileText( tr( "AVAILABLE SPACE" ), available ) );
    m_total->setText( tileText( tr( "TOTAL SPACE" ), mibOf( layout.value( QStringLiteral( "total_mib" ) ) ) ) );

    const QJsonObject vgPlan = plan().value( QStringLiteral( "vg" ) ).toObject();
    m_vgLabel->setText( vg.isEmpty() ? vgPlan.value( QStringLiteral( "name" ) ).toString()
                                     : tr( "%1 (%2 free of %3)" )
                                           .arg( vg.value( QStringLiteral( "name" ) ).toString(),
                                                 StorageModel::humanSize( mibOf( vg.value( QStringLiteral( "free_mib" ) ) ) ),
                                                 StorageModel::humanSize( mibOf( vg.value( QStringLiteral( "size_mib" ) ) ) ) ) );

    QStringList lines;
    if ( !m_notice.isEmpty() )
    {
        lines << QStringLiteral( "<span style='color:#B9770E'>ⓘ %1</span>" ).arg( m_notice.toHtmlEscaped() );
    }
    for ( const QString& e : m_model->errors() )
    {
        lines << QStringLiteral( "<span style='color:#C0392B'>✖ %1</span>" ).arg( e.toHtmlEscaped() );
    }
    for ( const QString& w : m_model->warnings() )
    {
        lines << QStringLiteral( "<span style='color:#B9770E'>⚠ %1</span>" ).arg( w.toHtmlEscaped() );
    }
    if ( lines.size() == ( m_notice.isEmpty() ? 0 : 1 ) && m_model->isValid() )
    {
        lines << QStringLiteral( "<span style='color:#1F9E96'>✔ %1</span>" )
                     .arg( tr( "The layout is valid. Nothing is written to the disks before you click Install." ) );
    }
    m_status->setText( lines.join( QStringLiteral( "<br/>" ) ) );
}

// ==================================================================== details
void
CustomPage::showDetails()
{
    if ( m_loading )
    {
        return;
    }
    QTreeWidgetItem* row = m_tree->currentItem();
    const QString kind = row ? row->data( 0, KindRole ).toString() : QString();
    if ( kind == QStringLiteral( "item" ) )
    {
        m_currentItem = row->data( 0, IndexRole ).toInt();
        m_currentExisting.clear();
        loadItem( m_currentItem );
        m_details->setCurrentWidget( m_itemPage );
    }
    else if ( kind == QStringLiteral( "existing" ) )
    {
        m_currentItem = -1;
        m_currentExisting = row->data( 0, PathRole ).toString();
        const bool deleted = isDeleted( m_currentExisting );
        const int user = itemUsing( m_currentExisting );
        const bool lv = existingLvSize( m_currentExisting ) >= 0;
        m_existingInfo->setText( tr( "<b>%1</b><br/>%2<br/>%3" )
                                     .arg( m_currentExisting.toHtmlEscaped(),
                                           row->text( 1 ),
                                           row->text( 2 ).toHtmlEscaped() )
                                 + ( lv && !deleted && user < 0
                                         ? QStringLiteral( "<br/><br/>" )
                                             + tr( "Use it as a mount point to keep its data or reformat it; a "
                                                   "reformatted volume can also get another size." )
                                         : QString() ) );
        m_useButton->setVisible( !deleted && user < 0 );
        m_deleteButton->setText( deleted ? tr( "Keep this partition" ) : tr( "Delete this partition" ) );
        // what lives on an erased disk goes with it; a volume in a group is removed with the group
        const bool onWiped = [ & ]
        {
            for ( const QString& d : listOf( "wipe" ) )
            {
                if ( m_currentExisting.startsWith( d ) )
                {
                    return true;
                }
            }
            return false;
        }();
        m_deleteButton->setEnabled( user < 0 && !onWiped );
        m_details->setCurrentWidget( m_existingPage );
    }
    else
    {
        m_currentItem = -1;
        m_currentExisting.clear();
        m_details->setCurrentIndex( 0 );
    }
}

qint64
CustomPage::existingLvSize( const QString& path ) const
{
    if ( path.isEmpty() )
    {
        return -1;
    }
    for ( const auto& vg : m_model->scan().value( QStringLiteral( "vgs" ) ).toArray() )
    {
        for ( const auto& lv : vg.toObject().value( QStringLiteral( "lvs" ) ).toArray() )
        {
            if ( lv.toObject().value( QStringLiteral( "path" ) ).toString() == path )
            {
                return mibOf( lv.toObject().value( QStringLiteral( "size_mib" ) ) );
            }
        }
    }
    return -1;
}

qint64
CustomPage::existingPartitionSize( const QString& path ) const
{
    for ( const auto& d : m_model->scan().value( QStringLiteral( "disks" ) ).toArray() )
    {
        for ( const auto& p : d.toObject().value( QStringLiteral( "partitions" ) ).toArray() )
        {
            if ( p.toObject().value( QStringLiteral( "path" ) ).toString() == path )
            {
                return mibOf( p.toObject().value( QStringLiteral( "size_mib" ) ) );
            }
        }
    }
    return 0;
}

QStringList
CustomPage::freeMountPoints( int except ) const
{
    QStringList taken;
    const QJsonArray list = items();
    for ( int i = 0; i < list.size(); ++i )
    {
        if ( i != except )
        {
            taken << list.at( i ).toObject().value( QStringLiteral( "mount" ) ).toString();
        }
    }
    QStringList free;
    for ( const QString& m : kMountSuggestions )
    {
        if ( m == QStringLiteral( "swap" ) || !taken.contains( m ) )  // more than one swap is fine
        {
            free << m;
        }
    }
    return free;
}

void
CustomPage::loadItem( int index )
{
    const QJsonObject it = items().at( index ).toObject();
    m_loading = true;
    {
        // only the mount points that no other item has taken (the item's own stays in the list)
        const QSignalBlocker blocker( m_mount );
        m_mount->clear();
        m_mount->addItems( freeMountPoints( index ) );
    }
    m_mount->setEditText( it.value( QStringLiteral( "mount" ) ).toString() );
    const bool existing = !it.value( QStringLiteral( "existing" ) ).toString().isEmpty();
    const QJsonValue size = it.value( QStringLiteral( "size_mib" ) );
    if ( existing )
    {
        // A reused logical volume can get another size when it is reformatted (its data is
        // erased anyway); a reused partition keeps its size, as in Anaconda.
        const QString path = it.value( QStringLiteral( "existing" ) ).toString();
        const qint64 lvSize = existingLvSize( path );
        const qint64 current = lvSize >= 0 ? lvSize : existingPartitionSize( path );
        const bool reformat = it.value( QStringLiteral( "format" ) ).toBool();
        m_rest->setVisible( false );
        m_size->setEnabled( lvSize >= 0 && reformat );
        m_size->setValue( qMax< double >( 0.1, ( size.isNull() ? double( current ) : size.toDouble() ) / 1024.0 ) );
        m_sizeNote->setText( lvSize < 0 ? tr( "A partition keeps its size. For another size, delete it and add a new "
                                               "mount point." )
                             : reformat ? QString()
                                        : tr( "To change the size, tick Reformat (the volume's data is erased)." ) );
    }
    else
    {
        m_rest->setVisible( true );
        m_rest->setChecked( size.isNull() );
        m_size->setEnabled( !size.isNull() );
        m_size->setValue( size.isNull() ? qMax< double >( 0.1, double( m_model->resolvedSize( index ) ) / 1024.0 )
                                        : size.toDouble() / 1024.0 );
        m_sizeNote->clear();
    }
    m_sizeNote->setVisible( !m_sizeNote->text().isEmpty() );
    m_type->setCurrentIndex( m_type->findData( it.value( QStringLiteral( "type" ) ).toString( QStringLiteral( "partition" ) ) ) );
    m_fs->setCurrentIndex( m_fs->findData( it.value( QStringLiteral( "fs" ) ).toString() ) );
    m_name->setText( it.value( QStringLiteral( "name" ) ).toString() );
    m_label->setText( it.value( QStringLiteral( "label" ) ).toString() );
    m_reuseLabel->setText( existing ? it.value( QStringLiteral( "existing" ) ).toString() : tr( "new" ) );
    m_reformat->setChecked( it.value( QStringLiteral( "format" ) ).toBool() );
    m_reformat->setVisible( existing );
    m_fs->setEnabled( !existing || m_reformat->isChecked() );
    for ( QWidget* w : m_newOnly )
    {
        if ( w )
        {
            w->setVisible( !existing );
        }
    }
    const bool lvm = !existing && it.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" );
    for ( QWidget* w : m_lvmOnly )
    {
        if ( w )
        {
            w->setVisible( lvm );
        }
    }
    m_loading = false;
}

void
CustomPage::commitItem()
{
    if ( m_currentItem < 0 || m_currentItem >= items().size() )
    {
        return;
    }
    QJsonObject p = plan();
    QJsonArray list = items();
    QJsonObject it = list.at( m_currentItem ).toObject();
    const bool existing = !it.value( QStringLiteral( "existing" ) ).toString().isEmpty();
    const QString mount = m_mount->currentText().trimmed();
    it[ QStringLiteral( "mount" ) ] = mount;
    if ( !existing )
    {
        it[ QStringLiteral( "size_mib" ) ]
            = m_rest->isChecked() ? QJsonValue() : QJsonValue( double( qRound64( m_size->value() * 1024.0 ) ) );
        it[ QStringLiteral( "type" ) ] = m_type->currentData().toString();
        it[ QStringLiteral( "name" ) ] = m_name->text().trimmed();
    }
    else
    {
        it[ QStringLiteral( "format" ) ] = m_reformat->isChecked();
        const qint64 lvSize = existingLvSize( it.value( QStringLiteral( "existing" ) ).toString() );
        const qint64 wanted = qRound64( m_size->value() * 1024.0 );
        if ( lvSize >= 0 && m_reformat->isChecked() && qAbs( wanted - lvSize ) >= 64 )
        {
            it[ QStringLiteral( "size_mib" ) ] = double( wanted );  // resized before it is formatted
        }
        else
        {
            it.remove( QStringLiteral( "size_mib" ) );
        }
    }
    QString fs = m_fs->currentData().toString();
    if ( mount == QStringLiteral( "swap" ) )  // the mount point decides for the obvious cases
    {
        fs = QStringLiteral( "swap" );
    }
    else if ( mount == QStringLiteral( "/boot/efi" ) )
    {
        fs = QStringLiteral( "vfat" );
    }
    it[ QStringLiteral( "fs" ) ] = fs;
    it[ QStringLiteral( "label" ) ] = m_label->text().trimmed();
    list[ m_currentItem ] = it;
    p[ QStringLiteral( "items" ) ] = list;
    setPlan( p, m_currentItem );
}

// ==================================================================== actions
void
CustomPage::addMountPoint()
{
    QDialog dialog( this );
    dialog.setWindowTitle( tr( "Add a new mount point" ) );
    auto* layout = new QVBoxLayout( &dialog );
    auto* intro = new QLabel( tr( "More customisation options (file system, label, volume name) are available "
                                  "after creating the mount point." ),
                              &dialog );
    intro->setWordWrap( true );
    layout->addWidget( intro );
    auto* form = new QFormLayout;
    auto* mount = new QComboBox( &dialog );
    mount->setEditable( true );
    const QStringList free = freeMountPoints();
    mount->addItems( free );
    mount->setEditText( free.contains( QStringLiteral( "/home" ) ) ? QStringLiteral( "/home" )
                                                                     : free.value( 0 ) );
    form->addRow( tr( "Mount point:" ), mount );
    auto* size = new QLineEdit( &dialog );
    size->setPlaceholderText( tr( "e.g. 20 GiB or 512 MiB; empty: the remaining space" ) );
    form->addRow( tr( "Desired capacity:" ), size );
    auto* type = new QComboBox( &dialog );
    type->addItem( tr( "LVM (logical volume)" ), true );
    type->addItem( tr( "Standard partition" ), false );
    form->addRow( tr( "Device type:" ), type );
    layout->addLayout( form );
    auto* buttons = new QDialogButtonBox( QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog );
    buttons->button( QDialogButtonBox::Ok )->setText( tr( "Add mount point" ) );
    connect( buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept );
    connect( buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject );
    layout->addWidget( buttons );
    if ( dialog.exec() != QDialog::Accepted )
    {
        return;
    }
    // "20", "20G", "20 GiB", "512 MiB", "1.5 TiB"
    qint64 mib = 0;
    const QString text = size->text().trimmed().toLower().remove( QLatin1Char( ' ' ) );
    if ( !text.isEmpty() )
    {
        static const QRegularExpression re( QStringLiteral( "^([0-9]+(?:[.,][0-9]+)?)(m|mb|mib|g|gb|gib|t|tb|tib)?$" ) );
        const auto match = re.match( text );
        if ( !match.hasMatch() )
        {
            QMessageBox::warning( this, tr( "Add a new mount point" ), tr( "Unknown size: %1" ).arg( size->text() ) );
            return;
        }
        double value = match.captured( 1 ).replace( QLatin1Char( ',' ), QLatin1Char( '.' ) ).toDouble();
        const QString unit = match.captured( 2 );
        if ( unit.startsWith( QLatin1Char( 'm' ) ) )
        {
            mib = qint64( value );
        }
        else if ( unit.startsWith( QLatin1Char( 't' ) ) )
        {
            mib = qint64( value * 1024 * 1024 );
        }
        else
        {
            mib = qint64( value * 1024 );
        }
    }
    QJsonObject p = plan();
    QJsonArray list = items();
    const QString mountPoint = mount->currentText().trimmed();
    QJsonObject item = newItem( mountPoint, mib, type->currentData().toBool() );

    // Like Anaconda: a new logical volume gets at most the space that is free in the volume group.
    // (Not when a volume takes "the remaining space": that one shrinks to make room.)
    QString notice;
    const QJsonObject vg = m_model->layout().value( QStringLiteral( "vg" ) ).toObject();
    bool fillVolume = false;
    for ( const auto& v : list )
    {
        const QJsonObject o = v.toObject();
        fillVolume = fillVolume
            || ( o.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" )
                 && o.value( QStringLiteral( "size_mib" ) ).isNull()
                 && o.value( QStringLiteral( "existing" ) ).toString().isEmpty() );
    }
    if ( mib > 0 && !vg.isEmpty() && !fillVolume && item.value( QStringLiteral( "type" ) ).toString() == QStringLiteral( "lvm" ) )
    {
        const qint64 free = mibOf( vg.value( QStringLiteral( "free_mib" ) ) );
        if ( mib > free && free >= 256 )
        {
            notice = tr( "Only %1 is free in volume group %2, so %3 gets %1. To give it more, make another volume "
                         "(for example /) smaller first, then change the size of %3." )
                         .arg( StorageModel::humanSize( free ), vg.value( QStringLiteral( "name" ) ).toString(), mountPoint );
            item[ QStringLiteral( "size_mib" ) ] = double( free );
        }
        else if ( mib > free )
        {
            notice = tr( "Volume group %1 has no free space for %2: make another volume (for example /) smaller first." )
                         .arg( vg.value( QStringLiteral( "name" ) ).toString(), mountPoint );
        }
    }
    list.append( item );
    p[ QStringLiteral( "items" ) ] = list;
    setPlan( p, int( list.size() ) - 1 );
    m_notice = notice;  // shown with the check results until the next change
    updateFromCheck();
}

void
CustomPage::removeSelected()
{
    if ( m_currentItem >= 0 )
    {
        QJsonObject p = plan();
        QJsonArray list = items();
        list.removeAt( m_currentItem );
        p[ QStringLiteral( "items" ) ] = list;
        setPlan( p );
    }
    else if ( !m_currentExisting.isEmpty() )
    {
        toggleDeleteExisting();
    }
}

void
CustomPage::resetAll()
{
    QJsonObject p = plan();
    p[ QStringLiteral( "mode" ) ] = QString();  // makes enter() start over
    m_model->setPlan( p );
    enter( m_disks, m_encrypt );
}

void
CustomPage::createAutomatically( const QString& mode )
{
    const auto answer = QMessageBox::question(
        this,
        tr( "Create automatically" ),
        tr( "Replace the mount points with the recommended %1 layout? It uses the whole of %2, so everything on "
            "these disks is marked for deletion. You can still change everything; nothing is written before you "
            "click Install." )
            .arg( mode == QStringLiteral( "lvm" ) ? tr( "LVM" ) : tr( "standard" ), m_disks.join( QStringLiteral( ", " ) ) ) );
    if ( answer != QMessageBox::Yes )
    {
        return;
    }
    QString error;
    QJsonObject fresh = m_model->automaticPlan( mode, mode == QStringLiteral( "lvm" ) ? m_disks : m_disks.mid( 0, 1 ),
                                                defaultFs(), -1, m_encrypt, &error );
    if ( fresh.isEmpty() )
    {
        QMessageBox::warning( this, tr( "Create automatically" ), error );
        return;
    }
    fresh[ QStringLiteral( "disks" ) ] = QJsonArray::fromStringList( m_disks );
    fresh[ QStringLiteral( "mode" ) ] = QStringLiteral( "custom" );
    fresh[ QStringLiteral( "encrypt" ) ] = m_encrypt;
    setPlan( fresh );
}

void
CustomPage::eraseDisks()
{
    const auto answer
        = QMessageBox::question( this,
                                 tr( "Erase the selected disks" ),
                                 tr( "Mark everything on %1 for deletion? This happens only when the installation "
                                     "starts." )
                                     .arg( m_disks.join( QStringLiteral( ", " ) ) ) );
    if ( answer != QMessageBox::Yes )
    {
        return;
    }
    QJsonObject p = plan();
    p[ QStringLiteral( "wipe" ) ] = QJsonArray::fromStringList( m_disks );
    // mount points that reused something on these disks are new again
    QJsonArray list;
    for ( const auto& v : items() )
    {
        QJsonObject it = v.toObject();
        const QString existing = it.value( QStringLiteral( "existing" ) ).toString();
        if ( !existing.isEmpty() && isDeleted( existing ) )
        {
            continue;
        }
        list.append( it );
    }
    p[ QStringLiteral( "items" ) ] = list;
    setPlan( p );
}

void
CustomPage::modifyVolumeGroup()
{
    QJsonObject p = plan();
    QJsonObject vg = p.value( QStringLiteral( "vg" ) ).toObject();
    QDialog dialog( this );
    dialog.setWindowTitle( tr( "Volume group" ) );
    auto* layout = new QVBoxLayout( &dialog );
    auto* form = new QFormLayout;
    auto* choice = new QComboBox( &dialog );
    choice->addItem( tr( "Create a new volume group" ), QString() );
    for ( const auto& v : m_model->volumeGroups() )
    {
        const QJsonObject o = v.toObject();
        const QString name = o.value( QStringLiteral( "name" ) ).toString();
        if ( !listOf( "delete_vgs" ).contains( name ) )
        {
            choice->addItem( tr( "Use the existing group %1 (%2 free)" )
                                 .arg( name, StorageModel::humanSize( mibOf( o.value( QStringLiteral( "free_mib" ) ) ) ) ),
                             name );
        }
    }
    if ( vg.value( QStringLiteral( "existing" ) ).toBool() )
    {
        choice->setCurrentIndex( qMax( 0, choice->findData( vg.value( QStringLiteral( "name" ) ).toString() ) ) );
    }
    form->addRow( tr( "Volume group:" ), choice );
    auto* name = new QLineEdit( vg.value( QStringLiteral( "name" ) ).toString( QStringLiteral( "nexus" ) ), &dialog );
    form->addRow( tr( "Name of the new group:" ), name );
    auto* keepFree = new QSpinBox( &dialog );
    keepFree->setRange( 0, 50 );
    keepFree->setSuffix( QStringLiteral( " %" ) );
    keepFree->setValue( vg.value( QStringLiteral( "free_percent" ) ).toInt() );
    keepFree->setToolTip( tr( "Space kept free in the group for snapshots and new volumes later. Volumes that use "
                          "\"the remaining space\" leave this much free." ) );
    form->addRow( tr( "Keep free:" ), keepFree );
    auto* where = new QLabel( tr( "A new group uses the free space of all selected disks (%1)." )
                                  .arg( m_disks.join( QStringLiteral( ", " ) ) ),
                              &dialog );
    where->setWordWrap( true );
    form->addRow( where );
    layout->addLayout( form );
    connect( choice,
             qOverload< int >( &QComboBox::currentIndexChanged ),
             &dialog,
             [ = ]
             {
                 const bool create = choice->currentData().toString().isEmpty();
                 name->setEnabled( create );
                 where->setVisible( create );
             } );
    name->setEnabled( choice->currentData().toString().isEmpty() );
    auto* buttons = new QDialogButtonBox( QDialogButtonBox::Ok | QDialogButtonBox::Cancel, &dialog );
    connect( buttons, &QDialogButtonBox::accepted, &dialog, &QDialog::accept );
    connect( buttons, &QDialogButtonBox::rejected, &dialog, &QDialog::reject );
    layout->addWidget( buttons );
    if ( dialog.exec() != QDialog::Accepted )
    {
        return;
    }
    const QString existing = choice->currentData().toString();
    vg[ QStringLiteral( "existing" ) ] = !existing.isEmpty();
    vg[ QStringLiteral( "name" ) ] = existing.isEmpty() ? name->text().trimmed() : existing;
    vg[ QStringLiteral( "free_percent" ) ] = keepFree->value();
    p[ QStringLiteral( "vg" ) ] = vg;
    setPlan( p, m_currentItem );
}

void
CustomPage::useExisting()
{
    if ( m_currentExisting.isEmpty() )
    {
        return;
    }
    bool ok = false;
    const QString mount = QInputDialog::getItem( this,
                                                 tr( "Use %1" ).arg( m_currentExisting ),
                                                 tr( "Mount point:" ),
                                                 freeMountPoints(),
                                                 0,
                                                 true,
                                                 &ok );
    if ( !ok || mount.trimmed().isEmpty() )
    {
        return;
    }
    const bool format = QMessageBox::question( this,
                                               tr( "Use %1" ).arg( m_currentExisting ),
                                               tr( "Reformat %1? Choose No to keep the data on it (for example an "
                                                   "existing /home)." )
                                                   .arg( m_currentExisting ) )
        == QMessageBox::Yes;
    QJsonObject it;
    it[ QStringLiteral( "mount" ) ] = mount.trimmed();
    it[ QStringLiteral( "existing" ) ] = m_currentExisting;
    it[ QStringLiteral( "format" ) ] = format;
    it[ QStringLiteral( "fs" ) ] = mount.trimmed() == QStringLiteral( "swap" ) ? QStringLiteral( "swap" ) : defaultFs();
    it[ QStringLiteral( "label" ) ] = QString();
    QJsonObject p = plan();
    QJsonArray list = items();
    list.append( it );
    p[ QStringLiteral( "items" ) ] = list;
    setPlan( p, int( list.size() ) - 1 );
}

void
CustomPage::toggleDeleteExisting()
{
    if ( m_currentExisting.isEmpty() || itemUsing( m_currentExisting ) >= 0 )
    {
        return;
    }
    QJsonObject p = plan();
    QStringList del = listOf( "delete" );
    QStringList vgs = listOf( "delete_vgs" );
    // a physical volume goes with its whole group: ask and remove the group
    for ( const auto& v : m_model->volumeGroups() )
    {
        const QJsonObject vg = v.toObject();
        const QString name = vg.value( QStringLiteral( "name" ) ).toString();
        for ( const auto& pv : vg.value( QStringLiteral( "pvs" ) ).toArray() )
        {
            if ( pv.toObject().value( QStringLiteral( "path" ) ).toString() != m_currentExisting )
            {
                continue;
            }
            if ( vgs.contains( name ) )
            {
                vgs.removeAll( name );
            }
            else if ( QMessageBox::question( this,
                                             tr( "Delete %1" ).arg( m_currentExisting ),
                                             tr( "%1 holds the volume group %2. Remove the whole group with all its "
                                                 "logical volumes?" )
                                                 .arg( m_currentExisting, name ) )
                      == QMessageBox::Yes )
            {
                vgs << name;
            }
            p[ QStringLiteral( "delete_vgs" ) ] = QJsonArray::fromStringList( vgs );
            setPlan( p, -1, m_currentExisting );
            return;
        }
    }
    if ( del.contains( m_currentExisting ) )
    {
        del.removeAll( m_currentExisting );
    }
    else
    {
        del << m_currentExisting;
    }
    p[ QStringLiteral( "delete" ) ] = QJsonArray::fromStringList( del );
    setPlan( p, -1, m_currentExisting );
}
