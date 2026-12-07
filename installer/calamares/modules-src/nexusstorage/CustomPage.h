/*   SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEXUSSTORAGE_CUSTOMPAGE_H
#define NEXUSSTORAGE_CUSTOMPAGE_H

#include <QJsonArray>
#include <QJsonObject>
#include <QWidget>

class QCheckBox;
class QComboBox;
class QDoubleSpinBox;
class QLabel;
class QLineEdit;
class QPushButton;
class QStackedWidget;
class QToolButton;
class QTreeWidget;
class QTreeWidgetItem;
class StorageModel;

/// Custom partitioning, mount point by mount point (like the RHEL installer).
class CustomPage : public QWidget
{
    Q_OBJECT
public:
    explicit CustomPage( StorageModel* model, QWidget* parent = nullptr );

    /// Shown for these disks; starts a new custom plan when the disks changed.
    void enter( const QStringList& disks, bool encrypt );

private:
    // plan editing
    QJsonObject plan() const;
    void setPlan( const QJsonObject& plan, int selectItem = -1, const QString& selectExisting = QString() );
    QJsonArray items() const;
    QStringList listOf( const char* key ) const;
    bool isDeleted( const QString& path ) const;
    int itemUsing( const QString& existingPath ) const;
    QStringList freeMountPoints( int except = -1 ) const;
    QString defaultFs() const;
    QJsonObject newItem( const QString& mount, qint64 sizeMib, bool lvm ) const;

    // view
    void rebuildTree();
    void updateFromCheck();
    void showDetails();
    void loadItem( int index );
    void commitItem();
    QString itemDescription( const QJsonObject& item ) const;

    // actions
    void addMountPoint();
    void removeSelected();
    void resetAll();
    void createAutomatically( const QString& mode );
    void eraseDisks();
    void modifyVolumeGroup();
    void useExisting();
    void toggleDeleteExisting();
    qint64 existingLvSize( const QString& path ) const;  // -1: not a logical volume
    qint64 existingPartitionSize( const QString& path ) const;

    StorageModel* m_model;
    QStringList m_disks;
    bool m_encrypt = false;
    bool m_loading = false;
    int m_currentItem = -1;
    QString m_currentExisting;

    QTreeWidget* m_tree = nullptr;
    QLabel* m_available = nullptr;
    QLabel* m_total = nullptr;
    QLabel* m_status = nullptr;
    QString m_notice;  // a note about the last change (e.g. a size that was reduced to the free space)
    QStackedWidget* m_details = nullptr;

    // item page
    QWidget* m_itemPage = nullptr;
    QComboBox* m_mount = nullptr;
    QDoubleSpinBox* m_size = nullptr;
    QCheckBox* m_rest = nullptr;
    QLabel* m_sizeNote = nullptr;  // why a reused device's size can or cannot change
    QComboBox* m_type = nullptr;
    QComboBox* m_fs = nullptr;
    QLabel* m_vgLabel = nullptr;
    QPushButton* m_vgModify = nullptr;
    QLineEdit* m_name = nullptr;
    QLineEdit* m_label = nullptr;
    QLabel* m_reuseLabel = nullptr;
    QCheckBox* m_reformat = nullptr;
    QList< QWidget* > m_newOnly;
    QList< QWidget* > m_lvmOnly;

    // existing page
    QWidget* m_existingPage = nullptr;
    QLabel* m_existingInfo = nullptr;
    QPushButton* m_useButton = nullptr;
    QPushButton* m_deleteButton = nullptr;
};

#endif
