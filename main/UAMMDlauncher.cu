#include "Simulation/Simulation.cuh"
#include "Utils/Plugins/PluginLoader.cuh"

#include <fstream>

using namespace uammd::structured;

static void usage() {
    uammd::System::log<uammd::System::CRITICAL>("Usage: UAMMDlauncher [--plugin path/libfoo.so]... input.json");
}

int main(int argc, char *argv[]) {

    std::vector<std::string> pluginPaths;
    std::string inputFilePath;

    for (int i = 1; i < argc; i++) {
        std::string arg = argv[i];
        if (arg == "--plugin") {
            if (i + 1 >= argc) { usage(); return EXIT_FAILURE; }
            pluginPaths.push_back(argv[++i]);
        } else if (inputFilePath.empty()) {
            inputFilePath = arg;
        } else {
            usage();
            return EXIT_FAILURE;
        }
    }

    if (inputFilePath.empty()) {
        uammd::System::log<uammd::System::CRITICAL>("No input file provided!");
        usage();
        return EXIT_FAILURE;
    }

    // Inputs that declare plugins are read here, the plugins are loaded and
    // the section is removed before handing the input to the core.
    JSON_TYPE js;
    try {
        for (const std::string& path : pluginPaths) {
            PluginUtils::loadPlugin(path);
        }
        std::ifstream ifs(inputFilePath);
        js = JSON_TYPE::parse(ifs, nullptr, false, true);
        if (!js.is_discarded() && js.is_object() && js.contains("plugins")) {
            PluginUtils::loadPluginsFromInput(js);
        } else {
            js = JSON_TYPE();
        }
    } catch (const std::exception& e) {
        // loadPlugin already logged the reason
        return EXIT_FAILURE;
    }

    if (!js.is_null()) {
        startSelfStartingSimulation(js);
    } else {
        startSelfStartingSimulation(inputFilePath);
    }

    return EXIT_SUCCESS;
}
