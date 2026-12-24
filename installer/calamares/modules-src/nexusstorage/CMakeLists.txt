# NexusOS storage step for Calamares: installation destination and custom (RHEL-style) partitioning.
# The partition planning and the disk changes are done by /usr/libexec/nexusos/nexusos-storage.
#
#   SPDX-License-Identifier: BSD-2-Clause
#
include_directories(${PROJECT_BINARY_DIR}/src/libcalamaresui)
calamares_add_plugin(nexusstorage
    TYPE viewmodule
    EXPORT_MACRO PLUGINDLLEXPORT_PRO
    SOURCES
        CustomPage.cpp
        DestinationPage.cpp
        NexusStorageJob.cpp
        NexusStorageViewStep.cpp
        StorageModel.cpp
    SHARED_LIB
    NO_CONFIG
)
