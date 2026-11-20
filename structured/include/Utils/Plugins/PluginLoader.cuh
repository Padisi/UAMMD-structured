#pragma once

/* Launcher side of the UAMMD-structured plugin mechanism.
 *
 * Plugins come from three places, all handled here:
 *   - the "plugins" section of the input:
 *         "plugins": {"labels": ["name", "version", "path"],
 *                     "data":   [["quartic", "0.1.0", "/abs/path/libquartic.so"]]}
 *     ("path" is optional; if it is missing or does not exist the plugin is
 *      searched by name, see below),
 *   - explicit paths (UAMMDlauncher --plugin path/libfoo.so),
 *   - the UAMMD_STRUCTURED_PLUGIN_PATH environment variable: a ':' separated
 *     list of directories where lib<name>.so is searched for.
 *
 * Header only, so the core library does not need to be rebuilt to use it.
 */

#include <dlfcn.h>

#include <cstdlib>
#include <filesystem>
#include <set>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#include "uammd.cuh"
#include "Input/Input.cuh"
#include "Utils/Plugins/Plugin.cuh"
#include "Interactor/InteractorFactory.cuh"
#include "Integrator/IntegratorFactory.cuh"
#include "SimulationStep/SimulationStepFactory.cuh"

namespace uammd {
namespace structured {
namespace PluginUtils {

inline std::vector<std::string> pluginSearchPath()
{
    std::vector<std::string> dirs;
    const char* env = std::getenv("UAMMD_STRUCTURED_PLUGIN_PATH");
    if (!env) {
        return dirs;
    }
    std::stringstream ss(env);
    std::string dir;
    while (std::getline(ss, dir, ':')) {
        if (!dir.empty()) {
            dirs.push_back(dir);
        }
    }
    return dirs;
}

// Path given in the input if it exists, otherwise lib<name>.so in UAMMD_STRUCTURED_PLUGIN_PATH.
inline std::string resolvePlugin(const std::string& name, const std::string& path)
{
    namespace fs = std::filesystem;
    if (!path.empty() && fs::exists(path)) {
        return path;
    }
    for (const std::string& dir : pluginSearchPath()) {
        for (const std::string& file : {"lib" + name + ".so", name + ".so"}) {
            fs::path candidate = fs::path(dir) / file;
            if (fs::exists(candidate)) {
                return candidate.string();
            }
        }
    }
    std::string msg = "Plugin '" + name + "' not found";
    if (!path.empty()) {
        msg += " (path '" + path + "' does not exist)";
    }
    msg += ". Add its directory to UAMMD_STRUCTURED_PLUGIN_PATH.";
    System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
    throw std::runtime_error(msg);
}

inline size_t registeredComponents()
{
    using IF = Interactor::InteractorFactory;
    auto& interactors = IF::getInstance();
    return interactors.getCreators<IF::Creator>().size() +
           interactors.getCreators<IF::NonBondedCreator>().size() +
           interactors.getCreators<IF::PatchyParticleCreator>().size() +
           Integrator::IntegratorFactory::getInstance().getCreators().size() +
           SimulationStep::SimulationStepFactory::getInstance().getCreators().size();
}

/* dlopen the plugin, which registers its components, and check it was built
 * against a compatible core. Loading the same file twice is a no-op. */
inline void loadPlugin(const std::string& path, const std::string& expectedName = "",
                       const std::string& expectedVersion = "")
{
    static std::set<std::string> loaded;
    const std::string canonical = std::filesystem::weakly_canonical(path).string();
    if (loaded.count(canonical)) {
        return;
    }

    const size_t before = registeredComponents();

    // RTLD_GLOBAL: the plugin shares the factories (and any other symbol) of libuammd_structured.
    void* handle = dlopen(canonical.c_str(), RTLD_NOW | RTLD_GLOBAL);
    if (!handle) {
        std::string msg = std::string("Cannot load plugin: ") + dlerror();
        System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
        throw std::runtime_error(msg);
    }

    auto infoFn = reinterpret_cast<UAMMDStructuredPluginInfoFn>(dlsym(handle, UAMMD_STRUCTURED_PLUGIN_INFO_SYMBOL));
    if (!infoFn) {
        std::string msg = canonical + " is not a UAMMD-structured plugin (missing UAMMD_STRUCTURED_PLUGIN(...))";
        System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
        throw std::runtime_error(msg);
    }
    const UAMMDStructuredPluginInfo* info = infoFn();

    if (info->abiVersion != UAMMD_STRUCTURED_PLUGIN_ABI_VERSION) {
        std::string msg = "Plugin '" + std::string(info->name) + "' was built for plugin ABI " +
                          std::to_string(info->abiVersion) + " but this UAMMD-structured uses ABI " +
                          std::to_string(UAMMD_STRUCTURED_PLUGIN_ABI_VERSION) + ". Rebuild the plugin.";
        System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
        throw std::runtime_error(msg);
    }
    if (info->realSize != static_cast<int>(sizeof(real))) {
        auto prec = [](int s) { return s == 4 ? "SINGLE" : "DOUBLE"; };
        std::string msg = "Plugin '" + std::string(info->name) + "' was built in " + prec(info->realSize) +
                          " precision but UAMMD-structured uses " + prec(sizeof(real)) + ". Rebuild the plugin.";
        System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
        throw std::runtime_error(msg);
    }
    if (!expectedName.empty() && expectedName != info->name) {
        std::string msg = "Expected plugin '" + expectedName + "' but " + canonical + " is '" + info->name + "'";
        System::log<System::CRITICAL>("[Plugin] %s", msg.c_str());
        throw std::runtime_error(msg);
    }
    if (!expectedVersion.empty() && expectedVersion != info->version) {
        System::log<System::WARNING>("[Plugin] Input was generated with %s %s but %s is loaded",
                                     info->name, expectedVersion.c_str(), info->version);
    }

    loaded.insert(canonical);
    System::log<System::MESSAGE>("[Plugin] Loaded %s %s (%zu component(s)) from %s",
                                 info->name, info->version, registeredComponents() - before, canonical.c_str());
}

/* Load the plugins listed in the "plugins" section of the input and remove the
 * section, so the core does not report it as an unused input path. */
inline void loadPluginsFromInput(JSON_TYPE& js)
{
    if (!js.is_object() || !js.contains("plugins")) {
        return;
    }
    const JSON_TYPE& section = js["plugins"];
    std::vector<std::string> labels = section.at("labels").get<std::vector<std::string>>();
    auto column = [&labels](const std::string& label) -> int {
        for (size_t i = 0; i < labels.size(); i++) {
            if (labels[i] == label) {
                return static_cast<int>(i);
            }
        }
        return -1;
    };
    const int iName = column("name"), iVersion = column("version"), iPath = column("path");
    if (iName < 0) {
        throw std::runtime_error("[Plugin] the \"plugins\" section needs a \"name\" label");
    }
    for (const JSON_TYPE& row : section.at("data")) {
        const std::string name    = row.at(iName).get<std::string>();
        const std::string version = iVersion >= 0 ? row.at(iVersion).get<std::string>() : "";
        const std::string path    = iPath >= 0 ? row.at(iPath).get<std::string>() : "";
        loadPlugin(resolvePlugin(name, path), name, version);
    }
    js.erase("plugins");
}

} // namespace PluginUtils
} // namespace structured
} // namespace uammd
