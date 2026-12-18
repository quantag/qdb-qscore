/*
 * Copyright (c) 2024 Quantag IT Solutions GmbH
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 */

#pragma once
#include <cstring>   // for strcmp
#include <iostream>
#include <fstream>
#include <sstream>
#include <string>
#include <map>

#define RENDER_CIRCUIT_KEY          "render.circuit"
#define DEMO_FILE_KEY               "demo.file"
#define SOURCE_FOLDER_KEY           "source.folder"
#define LOG_LEVEL_KEY               "log.level"
#define QVM_TYPE_KEY                "qvm.type"
#define CUDAQ_SRV_KEY               "cudaq.srv"
#define VENV_ROOT_KEY               "venv.root"
#define PROJECTS_ROOT_KEY           "projects.root"
#define CPP_QASM_TOOL_KEY           "cpp.qasm.tool"   // CUDA-Q C++ -> OpenQASM translator
#define CPP_QASM_TOOL_DEFAULT       "cudaq-cpp-qasm"
// C with QNative circuits -> OpenQASM 2.0 with source lines. The program is built and RUN, so by default the
// request goes to the executor (POST {"path": ...} to qnative.exec.endpoint, the sandbox that runs Python);
// qnative.qasm.tool, when set instead, runs "<tool> <file>" here (a development machine with QNative installed)
#define QNATIVE_EXEC_ENDPOINT_KEY   "qnative.exec.endpoint"
#define QNATIVE_QASM_TOOL_KEY       "qnative.qasm.tool"
#define QNATIVE_RUNS_KEY            "qnative.runs"
// QSCore as a gdb server (GdbGateway): the public ports, the host name gdb connects to, how long a
// session's port stays open, whether only the DAP session's address may connect
#define GDB_PORTS_KEY               "gdb.ports"
#define GDB_HOST_KEY                "gdb.host"
#define GDB_TIMEOUT_KEY             "gdb.timeout"
#define GDB_CHECK_IP_KEY            "gdb.check.ip"


#define PYTHON_EXEC_ENDPOINT_KEY    "python.exec.endpoint"


#define MODE_KEY                "mode"
#define FILE_KEY                "file"
#define TEST_FOLDER_KEY         "test.folder"
#define OUTPUT_FILE_KEY         "output.file"
#define DAP_HOST_KEY            "dap.host"
#define WS_HOST_KEY             "ws.host"
#define NODENAME_KEY            "node"

 // defaults
#define DEMO_FILE_DEFAULT       "./file1.qasm"
#define SOURCE_FOLDER_DEFAULT   "/var/dap/"
#define CUDAQ_SRV_DEFAULT       "https://cloud.quantag-it.com/api1/run"

#define MODE_DEFAULT            "server"
#define FILE_DEFAULT            ""
#define TEST_FOLDER_DEFAULT     "../test/qasm"
#define OUTPUT_FILE_DEFAULT     "results.json"
#define DAP_HOST_DEFAULT        "127.0.0.1"
#define WS_HOST_DEFAULT         "127.0.0.1"
#define NODENAME_DEFAULT        "node"



class ConfigLoader {
public:
    // Load the properties file and parse it
    bool load(const std::string& filename) {
        std::ifstream file(filename);
        if (!file.is_open()) {
            return false;
        }

        std::string line;
        while (std::getline(file, line)) {
            // Ignore empty lines and comments
            if (line.empty() || line[0] == '#') {
                continue;
            }

            std::istringstream lineStream(line);
            std::string key, value;

            if (std::getline(lineStream, key, '=') && std::getline(lineStream, value)) {
                key = trim(key);
                value = trim(value);
                properties_[key] = value;
            }
        }

        file.close();
        return true;
    }

    // Helper: get value with default
    std::string getOrDefault(const std::string& key, const std::string& def) const {
        auto it = properties_.find(key);
        if (it != properties_.end()) {
            std::string value = trim(it->second);
            return value;
        }
        return def;
    }

    // Helpers for overriding from CLI
    void set(const std::string& key, const std::string& value) {
        properties_[key] = value;
    }

    // Accessors
    bool isRenderCircuit() {
        std::string val = getOrDefault(RENDER_CIRCUIT_KEY, "1");
        return !(val == "0" || val == "false");
    }

    int getLogLevel() {
        return std::stoi(getOrDefault(LOG_LEVEL_KEY, "2"));
    }

    std::string getSourceFolder() {
        return getOrDefault(SOURCE_FOLDER_KEY, SOURCE_FOLDER_DEFAULT);
    }

    std::string getVenvRoot() {
        return getOrDefault(VENV_ROOT_KEY, "");
    }

    std::string getProjectsRoot() {
        return getOrDefault(PROJECTS_ROOT_KEY, "");
    }

    // Program that translates a CUDA-Q C++ file to OpenQASM 2.0 (JSON on stdout)
    std::string getCppQasmTool() {
        return getOrDefault(CPP_QASM_TOOL_KEY, CPP_QASM_TOOL_DEFAULT);
    }

    // QNative C: the executor's endpoint (default: python.exec.endpoint with /dec replaced by /qnative)
    std::string getQNativeExecEndpoint() {
        std::string e = getOrDefault(QNATIVE_EXEC_ENDPOINT_KEY, "");
        if (!e.empty()) return e;
        e = getPythonExecutorEndpoint();
        size_t p = e.rfind("/dec");
        return p != std::string::npos && p + 4 == e.size() ? e.substr(0, p) + "/qnative" : std::string();
    }

    std::string getQNativeQasmTool() {
        return getOrDefault(QNATIVE_QASM_TOOL_KEY, "");
    }

    int getQNativeRuns() {
        std::string v = getOrDefault(QNATIVE_RUNS_KEY, "64");
        int n = atoi(v.c_str());
        return n > 0 ? n : 64;
    }

    std::string getGdbPorts() {
        return getOrDefault(GDB_PORTS_KEY, "5560-5579");
    }

    std::string getGdbHost() {
        return getOrDefault(GDB_HOST_KEY, "cloud.quantag-it.com");
    }

    int getGdbTimeout() {
        int n = atoi(getOrDefault(GDB_TIMEOUT_KEY, "900").c_str());
        return n > 0 ? n : 900;
    }

    bool getGdbCheckIp() {
        return getOrDefault(GDB_CHECK_IP_KEY, "1") != "0";
    }

    std::string getPythonExecutorEndpoint() {
        return getOrDefault(PYTHON_EXEC_ENDPOINT_KEY, PYTHON_EXECUTER_ENDPONT_URL);
    }

    std::string getCudaQSrvEndpoint() {
        return getOrDefault(CUDAQ_SRV_KEY, CUDAQ_SRV_DEFAULT);
    }

    std::string getNodeName() {
        return getOrDefault(NODENAME_KEY, NODENAME_DEFAULT);
    }

    std::string getDemoFile() {
        return getOrDefault(DEMO_FILE_KEY, DEMO_FILE_DEFAULT);
    }

    std::string getQvmType() {
        return getOrDefault(QVM_TYPE_KEY, "qpp");
    }

    // New getters for CLI-style options
    std::string getMode() {
        return getOrDefault(MODE_KEY, MODE_DEFAULT);
    }

    std::string getFile() {
        return getOrDefault(FILE_KEY, FILE_DEFAULT);
    }

    std::string getTestFolder() {
        return getOrDefault(TEST_FOLDER_KEY, TEST_FOLDER_DEFAULT);
    }

    std::string getOutputFile() {
        return getOrDefault(OUTPUT_FILE_KEY, OUTPUT_FILE_DEFAULT);
    }

    std::string getDapHost() {
        return getOrDefault(DAP_HOST_KEY, DAP_HOST_DEFAULT);
    }

    std::string getWsHost() {
        return getOrDefault(WS_HOST_KEY, WS_HOST_DEFAULT);
    }

private:
    std::map<std::string, std::string> properties_;

    // Trim whitespace
    static std::string trim(const std::string& str) {
        size_t first = str.find_first_not_of(" \t\r\n");
        if (first == std::string::npos) return "";
        size_t last = str.find_last_not_of(" \t\r\n");
        return str.substr(first, last - first + 1);
    }
};
