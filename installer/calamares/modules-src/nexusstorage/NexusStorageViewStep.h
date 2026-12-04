/*   SPDX-License-Identifier: GPL-3.0-or-later */
#ifndef NEXUSSTORAGE_NEXUSSTORAGEVIEWSTEP_H
#define NEXUSSTORAGE_NEXUSSTORAGEVIEWSTEP_H

#include "DllMacro.h"
#include "utils/PluginFactory.h"
#include "viewpages/ViewStep.h"

class CustomPage;
class DestinationPage;
class QStackedWidget;
class StorageModel;

/// NexusOS storage step: installation destination, then (custom) mount points.
class PLUGINDLLEXPORT NexusStorageViewStep : public Calamares::ViewStep
{
    Q_OBJECT
public:
    explicit NexusStorageViewStep( QObject* parent = nullptr );
    ~NexusStorageViewStep() override;

    QString prettyName() const override;
    QString prettyStatus() const override;
    QWidget* widget() override;

    void next() override;
    void back() override;
    bool isNextEnabled() const override;
    bool isBackEnabled() const override;
    bool isAtBeginning() const override;
    bool isAtEnd() const override;

    void onActivate() override;
    void onLeave() override;
    Calamares::JobList jobs() const override;
    void setConfigurationMap( const QVariantMap& configurationMap ) override;

private:
    void updateNext();
    void storeBootSettings() const;

    StorageModel* m_model;
    QStackedWidget* m_widget;
    DestinationPage* m_destination;
    CustomPage* m_custom;
    bool m_scanned = false;
};

CALAMARES_PLUGIN_FACTORY_DECLARATION( NexusStorageViewStepFactory )

#endif
