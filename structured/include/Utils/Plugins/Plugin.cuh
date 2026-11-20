#pragma once

/* Plugin side of the UAMMD-structured plugin mechanism.
 *
 * A plugin is a shared library compiled outside the project that contains
 * ordinary components (REGISTER_INTERACTOR, REGISTER_SIMULATION_STEP, ...).
 * When the launcher dlopen()s it, the static constructors created by the
 * REGISTER_* macros add the components to the core factories.
 *
 * Every plugin must use UAMMD_STRUCTURED_PLUGIN(name, version) exactly once.
 * It exports a C symbol the loader reads to check that the plugin was
 * compiled against a compatible core (ABI version and floating point
 * precision) before any of its code is used.
 */

#include "global/defines.h"

// Increase when a change in the core breaks already compiled plugins.
#define UAMMD_STRUCTURED_PLUGIN_ABI_VERSION 1

extern "C" {

struct UAMMDStructuredPluginInfo {
    int         abiVersion;
    int         realSize;   // sizeof(uammd::real): 4 (SINGLE) or 8 (DOUBLE)
    const char* name;
    const char* version;
};

typedef const UAMMDStructuredPluginInfo* (*UAMMDStructuredPluginInfoFn)();

}

#define UAMMD_STRUCTURED_PLUGIN_INFO_SYMBOL "uammd_structured_plugin_info"

#define UAMMD_STRUCTURED_PLUGIN(pluginName, pluginVersion)                                                             \
    extern "C" __attribute__((visibility("default"))) const UAMMDStructuredPluginInfo* uammd_structured_plugin_info() \
    {                                                                                                                  \
        static const UAMMDStructuredPluginInfo info = {UAMMD_STRUCTURED_PLUGIN_ABI_VERSION,                            \
                                                       static_cast<int>(sizeof(uammd::real)),                          \
                                                       pluginName,                                                     \
                                                       pluginVersion};                                                 \
        return &info;                                                                                                  \
    }
