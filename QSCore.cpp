// QSCore.cpp : This file contains the 'main' function. Program execution begins and ends there.
//

/*
 * Copyright (c) 2024 Quantag IT Solutions GmbH
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 */

#include "dap/io.h"
#include "dap/network.h"
#include "dap/protocol.h"
#include "dap/session.h"

#include "Event.h"
#include "Debugger.h"

#include "ws/WSServer.h"

#include "Log.h"
#include "Utils.h"
#include "Typedefs.h"
#include "interfaces/iqvm.h"

#include "SessionStorage.h"

#include "qvm/QppQVM.h"
#include "ConfigLoader.h"

#include "Version.h"
#include "LaunchProgress.h"
#include "GdbGateway.h"

#ifdef ENABLE_CUDAQ
#include "qvm/CudaQVM.h"
#endif


#ifdef WIN32
    #include <fcntl.h>  // _O_BINARY
    #include <io.h>     // _setmode
#endif

#define DAP_SERVER_PORT     5555
#define WS_SERVER_PORT      5556

#define LOCALHOST           "127.0.0.1"
#define CONFIG_FILE         "QSCore.ini"


#define  quantumStateVariablesRef   1
#define  entanglementVariablesRef   2

// sourceContent holds the synthetic file source.
constexpr char sourceContent[] = R"(// OpenQASM 3.0;)";

void printUsage() {
    printf("Usage: ./QSCore [options]\n");
    printf("Options:\n");
    printf("  --help                 Print this help info\n");
    printf("  --server               Start QSCore in server mode (default)\n");
    printf("  --file <file.qasm>     Execute a single .qasm file and exit\n");
    printf("  --filed <file.qasm>    Debug a single .qasm file and exit\n");
    printf("  --test [folder]        Run performance tests using folder (default: ../test/qasm)\n");
    printf("  --output <file.json>   Where to save test results (default: results.json)\n");
    printf("  --config <file.ini>    Path to configuration file (default: QSCore.ini)\n");
    printf("  --dap-host <addr>      Address for DAP server (default: 127.0.0.1)\n");
    printf("  --ws-host <addr>       Address for WebSocket server (default: 127.0.0.1)\n");
}


static inline double log2_safe(double x) {
    return std::log(x) / std::log(2.0);
}

static double entropy_from_rho(double rho00, double rho11, const complexNumber& rho01) {
    double tr = rho00 + rho11;
    if (tr <= 0.0) return 0.0;

    rho00 /= tr;
    rho11 /= tr;
    complexNumber r01(rho01.a / tr, rho01.b / tr);

    double det = rho00 * rho11 - r01.norm2();
    det = std::max(0.0, std::min(0.25, det));

    double disc = std::max(0.0, 1.0 - 4.0 * det);
    double s = std::sqrt(disc);

    double l1 = 0.5 * (1.0 + s);
    double l2 = 0.5 * (1.0 - s);

    double H = 0.0;
    if (l1 > 1e-15) H -= l1 * log2_safe(l1);
    if (l2 > 1e-15) H -= l2 * log2_safe(l2);
    return H;
}

static std::vector<EntVar> compute_entanglement_single_qubit(
    const std::vector<complexNumber>& amps,
    int nqubits)
{
    std::vector<EntVar> out;
    if (nqubits <= 0) return out;

    const size_t dim = amps.size();
    if (dim != (size_t(1) << nqubits)) return out;

    // Defensive normalization
    double n2 = 0.0;
    for (const auto& a : amps) n2 += a.norm2();
    double invNorm = (n2 > 0.0) ? (1.0 / std::sqrt(n2)) : 1.0;

    out.reserve(nqubits + 2);

    double Smax = 0.0;
    double Ssum = 0.0;

    for (int qi = 0; qi < nqubits; ++qi) {
        double rho00 = 0.0;
        double rho11 = 0.0;
        complexNumber rho01(0.0, 0.0);

        const size_t bit = size_t(1) << qi;
        const size_t step = bit << 1;

        for (size_t base = 0; base < dim; base += step) {
            for (size_t off = 0; off < bit; ++off) {
                complexNumber a0 = amps[base + off] * invNorm;       // qi = 0
                complexNumber a1 = amps[base + off + bit] * invNorm; // qi = 1

                rho00 += a0.norm2();
                rho11 += a1.norm2();

                // rho01 += a0 * conj(a1)
                rho01 += a0 * a1.conj();
            }
        }

        double S = entropy_from_rho(rho00, rho11, rho01);

        Ssum += S;
        Smax = std::max(Smax, S);

        out.push_back({ "S_q" + std::to_string(qi), S });
    }

    out.push_back({ "S_max", Smax });
    out.push_back({ "S_avg", Ssum / std::max(1, nqubits) });

    return out;
}



double runQasmFile(ConfigLoader* cfg, const std::string fileName) {
    std::unique_ptr<BaseQVM> qvm;

    std::string qvmType = cfg->getQvmType();
    if (qvmType == "cudaq") {
#ifdef ENABLE_CUDAQ
        qvm = std::make_unique<CudaQVM>(cfg);
#else
        LOGE("CudaQVM requested but not compiled with ENABLE_CUDAQ.");
        return 1;
#endif
    }
    else {
        qvm = std::make_unique<QppQVM>(cfg);
    }

    LaunchStatus status;

    LOGE("Executing file [%s] on QVM [%s]", fileName.c_str(), qvm->getQVMName().c_str());
    auto start = std::chrono::steady_clock::now();

    int ret = qvm->run(fileName.c_str(), "", status);
    auto stop = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration<double>(stop - start);
    double timeSec = duration.count();

    LOGE("[%s] ret %d, codeType %d, framework %d, execution time: (%f sec)", fileName.c_str(), ret, status.codeType, status.pythonFramework, timeSec);
    return timeSec;
}

double debugQasmFile(ConfigLoader* cfg, const std::string fileName) {
    std::unique_ptr<BaseQVM> qvm;

    std::string qvmType = cfg->getQvmType();
    if (qvmType == "cudaq") {
#ifdef ENABLE_CUDAQ
        qvm = std::make_unique<CudaQVM>(cfg);
#else
        LOGE("CudaQVM requested but not compiled with ENABLE_CUDAQ.");
        return 1;
#endif
    }
    else {
        qvm = std::make_unique<QppQVM>(cfg);
    }

    LaunchStatus status;

    LOGE("Executing file [%s] on QVM [%s]", fileName.c_str(), qvm->getQVMName().c_str());
    auto start = std::chrono::steady_clock::now();

    int ret = qvm->debug(fileName, "", status);
    if (ret == 0) {
        double tm = 0;
        while (tm >= 0.) {
            tm = qvm->stepForward();
            LOGI("Line execution time: %d", tm);
        }
    }
    else {
        LOGE("QVM debug failed : %d", ret);
    }

    auto stop = std::chrono::steady_clock::now();
    auto duration = std::chrono::duration<double>(stop - start);
    double timeSec = duration.count();

    LOGE("[%s]  codeType %d, framework %d, execution time: (%f sec)", fileName.c_str(), status.codeType, status.pythonFramework, timeSec);
    return timeSec;
}

#include <omp.h>
void testOpenMP() {
    int max_threads = omp_get_max_threads(); 
    int num_procs = omp_get_num_procs();     

    LOGI( "Max threads: %d", max_threads);
    LOGI( "Available processors: %d", num_procs);

#ifdef QPP_OPENMP
    LOG(1, "Using OpenMP");
#else
    LOG(1, "Not using OpenMP");
#endif

#ifdef EIGEN_USE_BLAS
    LOG(1, "Using BLAS");
#else
    LOG(1, "Not using BLAS");
#endif

#ifdef __CUDACC__
    LOG(1, "CUDA available");
#else
    LOG(1, "CUDA not available");
#endif

#ifdef NVPL_ENABLED
    LOG(1, "Using NVPL");
#else
    LOG(1, "Not using NVPL");
#endif

#ifdef ENABLE_CUDAQ
    LOG(1, "CUDA-Q is enabled");
#else
    LOG(1, "CUDA-Q is disabled");
#endif

}

// Disassembly view: every line of the QASM that runs (IQVM::getSourcePerLines) gets an
// address QASM_BASE_ADDRESS + line index; the instruction pointer is the address of the
// next instruction. Instructions carry the source line they come from, so VS Code shows
// the source next to the QASM and keeps both in step.
static const int64_t QASM_BASE_ADDRESS = 0x1000;

static std::string qasmAddress(int64_t lineIndex) {
    char buf[32];
    snprintf(buf, sizeof(buf), "0x%llx", static_cast<long long>(QASM_BASE_ADDRESS + lineIndex));
    return buf;
}

static bool parseQasmAddress(const std::string& text, int64_t& lineIndex) {
    try {
        size_t pos = 0;
        long long value = std::stoll(text, &pos, 0);
        if (pos != text.size()) return false;
        lineIndex = value - QASM_BASE_ADDRESS;
        return true;
    }
    catch (...) {
        return false;
    }
}

// Address of the next instruction (the last instruction when the circuit has ended)
static std::string instructionPointer(IQVM* qvm) {
    std::vector<int> qasmLines = qvm->getInstructionQasmLines();
    int idx = qvm->getCurrentInstructionIndex();
    if (qasmLines.empty() || idx < 0) {
        return qasmAddress(0);
    }
    if (idx >= static_cast<int>(qasmLines.size())) {
        idx = static_cast<int>(qasmLines.size()) - 1;
    }
    return qasmAddress(qasmLines[idx]);
}

int main(int argc, char *argv[]) {
    std::string configFile = CONFIG_FILE;
    std::string mode = "server";
    std::string fileName;
    std::string testFolder = "../test/qasm";
    std::string outputFile = "results.json";
    std::string dapHost = LOCALHOST;
    std::string wsHost = LOCALHOST;

    for (int i = 1; i < argc; i++) {
        std::string arg = argv[i];

        if (arg == "--config" && i + 1 < argc) {
            configFile = argv[++i];
        }
        else if (arg == "--server") {
            mode = "server";
        }
        else if (arg == "--file" && i + 1 < argc) {
            mode = "file";
            fileName = argv[++i];
        }
        else if (arg == "--filed" && i + 1 < argc) {
            mode = "filed";
            fileName = argv[++i];
        }
        else if (arg == "--test") {
            mode = "test";
            if (i + 1 < argc && argv[i + 1][0] != '-') {
                testFolder = argv[++i];
            }
        }
        else if (arg == "--dap-host" && i + 1 < argc) {
            dapHost = argv[++i];
        }
        else if (arg == "--ws-host" && i + 1 < argc) {
            wsHost = argv[++i];
        }
        else if (arg == "--output" && i + 1 < argc) {
            outputFile = argv[++i];
        }
        else if (arg == "--help") {
            printUsage();
            return 0;
        }
        else {
            printf("Unknown option: %s\n", arg.c_str());
            printUsage();
            return 1;
        }
    }

    ConfigLoader cfg;
    bool configLoaded = cfg.load(configFile);
    int logLevel = 2;
    if (configLoaded) {
        logLevel = cfg.getLogLevel();
    }

    // initialize logger with required log level
    LOG_INIT(logLevel, "qs-core.log");
    LOG(logLevel, "QSCore  v%s. logLevel = %d", QSCORE_VERSION, logLevel);
    LOG(logLevel, "PythonExecEndpoint = [%s]", cfg.getPythonExecutorEndpoint().c_str());

    if (configLoaded) {
        LOGI("Loaded config file from '%s'", configFile.c_str());
        LOGI("Render circuit: %d", cfg.isRenderCircuit());
        LOGI("Demo file path: %s", cfg.getDemoFile().c_str());
        LOGI("Source folder path: %s", cfg.getSourceFolder().c_str());

    }
    else {
        LOGI("Could not load configuration file %s", configFile.c_str());
    }
    testOpenMP();

    WSServer wsock;
    SessionStorage &sessions = SessionStorage::getInstance();

	const dap::integer threadId = 100;
	const dap::integer frameId = 200;
	const dap::integer variablesReferenceId = 300;
	const dap::integer sourceReferenceId = 400;

    // Callback handler for a socket connection to the server
    auto onClientConnected =
        [&](const std::shared_ptr<dap::ReaderWriter>& socket) {
        // Signal events
        Event configured;
        Event terminate;

        // the address the client connects from: the only one its gdb server accepts (GdbGateway)
        const std::string clientAddress = socket->peerAddress();
        LOGI("== DAP client CONNECTED == [%s]", clientAddress.c_str());
        GdbGateway gdbGateway;
        bool gdbServerMode = false;

        auto session = dap::Session::create(&cfg);
        // Event handlers from the Debugger.
        auto onDebuggerEvent = [&](EventEnum onEvent) {
            switch (onEvent) {
                case EventEnum::Stepped: {
                    // The debugger has single-line stepped. Inform the client.
                    dap::StoppedEvent event;
                    event.reason = "step";
                    event.threadId = threadId;
                    session->send(event);
                    break;
                }
                case EventEnum::BreakpointHit: {
                    // The debugger has hit a breakpoint. Inform the client.
                    dap::StoppedEvent event;
                    event.reason = "breakpoint";
                    event.threadId = threadId;
                    session->send(event);
                    break;
                }
                case EventEnum::Paused: {
                    // The debugger has been suspended. Inform the client.
                    dap::StoppedEvent event;
                    event.reason = "pause";
                    event.threadId = threadId;
                    session->send(event);
                    break;
                }
            }
        };

        // Construct the debugger.
        session->createDebugger(onDebuggerEvent);

        // Set the session to close on invalid data. This ensures that data received over the network
        // receives a baseline level of validation before being processed.
        session->setOnInvalidData(dap::kClose);
        session->bind(socket);

  // The Initialize request is the first message sent from the client and
        // the response reports debugger capabilities.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Initialize
        session->registerHandler([](const dap::InitializeRequest&) {
            LOGI("[InitializeRequest]");

            dap::InitializeResponse response;
            response.supportsConfigurationDoneRequest = true;
            response.supportsDisassembleRequest = true;
     
            return response;
        });

        session->registerHandler([](const dap::EvaluateRequest&) {
            LOGI("[EvaluateRequest]");

            dap::EvaluateResponse response;
            response.result = "0";
            return response;
        });

        // Handle errors reported by the Session. These errors include protocol
      // parsing errors and receiving messages with no handler.
        session->onError([&](const char* msg) {         
            LOGE("dap::Session error: %s", msg);          
          //  terminate.fire();
        });

        // When the Initialize response has been sent, we need to send the
        // initialized event. We use the registerSentHandler() to ensure the
        // event is sent *after* the initialize response.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Events_Initialized
        session->registerSentHandler(
            [&](const dap::ResponseOrError<dap::InitializeResponse>&) {
                session->send(dap::InitializedEvent());
            });


        // The Threads request queries the debugger's list of active threads.
              // This example debugger only exposes a single thread.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Threads
        session->registerHandler([&](const dap::ThreadsRequest&) {
            LOGI("[ThreadsRequest]");

            dap::ThreadsResponse response;
            dap::Thread thread;
            thread.id = threadId;
            thread.name = "TheThread";
            response.threads.push_back(thread);
            return response;
            });

        // The StackTrace request reports the stack frames (call stack) for a
              // given thread. This example debugger only exposes a single stack frame
              // for the single thread.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_StackTrace
        session->registerHandler(
            [&](const dap::StackTraceRequest& request)
            -> dap::ResponseOrError<dap::StackTraceResponse> {

                LOGI("[StackTraceRequest]");
                if (request.threadId != threadId) {
                    return dap::Error("Unknown threadId '%d'",
                        int(request.threadId));
                }

                dap::Source source;
                source.sourceReference = 0;

                source.path = session->currentSourceFilePath;
                source.name = Utils::getShortName(session->currentSourceFilePath);

                dap::StackFrame frame;
                frame.line = session->debugger->currentLine();
                frame.column = 1;
                frame.name = "QuantumDebugger";
                frame.id = frameId;
                frame.source = source;

                // Enables 'Open Disassembly View'; the view highlights this instruction
                frame.instructionPointerReference = instructionPointer(session->debugger->getQVM());

                dap::StackTraceResponse response;
                response.stackFrames.push_back(frame);
                return response;
            });

        session->registerHandler(
            [&](const dap::DisassemblyRequest& request)
            -> dap::ResponseOrError<dap::DisassemblyResponse> {

                LOGI("[DisassemblyRequest] numSourceLines=%d %d %d", session->debugger->numSourceLines, 
			session->debugger->getQVM()->getSourcePerLines().size(), 
			session->debugger->getQVM()->isSourceCodeParsed());
                dap::DisassemblyResponse response;
                IQVM* qvm = session->debugger->getQVM();
                const std::vector<std::string>& qasm = qvm->getSourcePerLines();

                // Instruction index of every QASM line (-1 for declarations)
                std::vector<int> instructionOfLine(qasm.size(), -1);
                std::vector<int> qasmLines = qvm->getInstructionQasmLines();
                for (size_t k = 0; k < qasmLines.size(); k++) {
                    if (qasmLines[k] >= 0 && qasmLines[k] < static_cast<int>(qasm.size()))
                        instructionOfLine[qasmLines[k]] = static_cast<int>(k);
                }

                int64_t start = 0;
                if (!parseQasmAddress(request.memoryReference, start)) {
                    LOGI("[DisassemblyRequest] unknown memoryReference [%s]", request.memoryReference.c_str());
                }
                // one "byte" per instruction
                start += static_cast<int64_t>(request.offset.value(0));
                start += static_cast<int64_t>(request.instructionOffset.value(0));
                int64_t count = static_cast<int64_t>(request.instructionCount);
                if (count < 0) count = 0;
                if (count > 10000) count = 10000;

                dap::Source source;
                source.path = session->currentSourceFilePath;
                source.name = Utils::getShortName(session->currentSourceFilePath);

                // The adapter must return exactly instructionCount instructions; lines
                // outside the QASM are returned with address -1 (ignored by VS Code).
                for (int64_t k = 0; k < count; k++) {
                    int64_t i = start + k;
                    dap::DisassembledInstruction code;
                    if (!qvm->isSourceCodeParsed() || i < 0 || i >= static_cast<int64_t>(qasm.size())) {
                        code.address = "-1";
                        code.instruction = "";
                        response.instructions.push_back(code);
                        continue;
                    }
                    std::string text = qasm[static_cast<size_t>(i)];
                    Utils::trim(text);
                    code.address = qasmAddress(i);
                    code.instruction = text;
                    int idx = instructionOfLine[static_cast<size_t>(i)];
                    int line = idx >= 0 ? qvm->getInstructionSourceLine(idx) : 0;
                    if (line > 0) {
                        code.line = line;
                        code.location = source;
                    }
                    response.instructions.push_back(code);
                }
                LOGI("[DisassemblyRequest] memoryReference=%s start=%lld count=%lld qasmLines=%zu",
                    request.memoryReference.c_str(), static_cast<long long>(start),
                    static_cast<long long>(count), qasm.size());

                return response;
            });

        // The Scopes request reports all the scopes of the given stack frame.
        // This example debugger only exposes a single 'Locals' scope for the
        // single frame.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Scopes
        session->registerHandler(
            [&](const dap::ScopesRequest& request)
            -> dap::ResponseOrError<dap::ScopesResponse> {
                LOGI("[ScopesRequest]");

                if (request.frameId != frameId) {
                    return dap::Error("Unknown frameId '%d'", int(request.frameId));
                }

                /*dap::Scope scope;
                scope.name = "Locals";
                scope.presentationHint = "locals";
                scope.variablesReference = variablesReferenceId;

                dap::ScopesResponse response;
                response.scopes.push_back(scope);
                return response;*/
                dap::ScopesResponse response;

                {
                    dap::Scope s;
                    s.name = "Quantum State";
                    // no presentationHint needed
                    s.variablesReference = quantumStateVariablesRef; // NEW id
                    response.scopes.push_back(s);
                }

                {
                    dap::Scope s;
                    s.name = "Entanglement";
                    // no presentationHint needed
                    s.variablesReference = entanglementVariablesRef; // NEW id
                    response.scopes.push_back(s);
                }
                return response;
            });

        // The Variables request reports all the variables for the given scope.
              // This example debugger only exposes a single 'currentLine' variable
              // for the single 'Locals' scope.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Variables
        session->registerHandler(
            [&](const dap::VariablesRequest& request)
            -> dap::ResponseOrError<dap::VariablesResponse> {
                LOGI("[VariablesRequest] ref=%d", int(request.variablesReference));

                //if (request.variablesReference != variablesReferenceId) {
                //    return dap::Error("Unknown variablesReference '%d'",
               //         int(request.variablesReference));
               // }
                dap::VariablesResponse response;

                switch(request.variablesReference) {
                    case quantumStateVariablesRef: {
                            std::vector<complexNumber> qubits = session->debugger->getQVMVariables();
                            unsigned char idx = 0;
                            for (complexNumber item : qubits) {
                                dap::Variable qubitVar;
                                qubitVar.name = "|" + Utils::toBinaryString(idx, session->debugger->getQubitsCount()) + ">";
                                qubitVar.value = Utils::complex2str(item);
                                qubitVar.type = "complex";
                                idx++;
                                response.variables.push_back(qubitVar);

                                LOGD("adding variable %s", qubitVar.name.c_str());
                            }

                            return response;
                            }
                            

                    case entanglementVariablesRef: {
                        auto amps = session->debugger->getQVMVariables();
                        int n = session->debugger->getQubitsCount();

                        auto ent = compute_entanglement_single_qubit(amps, n);

                        for (const auto& e : ent) {
                            dap::Variable v;
                            v.name = e.name;
                            v.value = std::to_string(e.value);
                            v.type = "double";
                            response.variables.push_back(v);
                        }
                        return response;
                    }

                        
                    default:
                        return dap::Error("Unknown variablesReference '%d'",
                            int(request.variablesReference));
                    }
            });
        // The Pause request instructs the debugger to pause execution of one or
        // all threads.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Pause
        session->registerHandler([&](const dap::PauseRequest&) {
            LOGI("[PauseRequest]");

            session->debugger->pause();
            return dap::PauseResponse();
            });

        // The Continue request instructs the debugger to resume execution of
        // one or all threads.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Continue
        session->registerHandler([&](const dap::ContinueRequest&) {
            LOGI("[ContinueRequest]");

            if (session->debugger->continueDebugger()) {
                // Instruction stepping mode reached the end of the circuit
                LOGI("Program finished on Continue; sending TerminatedEvent");
                dap::TerminatedEvent tev;
                session->send(tev);
                terminate.fire();
            }
            return dap::ContinueResponse();
            });

        // The Next request instructs the debugger to single line step for a
        // specific thread.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Next
        session->registerHandler([&](const dap::NextRequest& req) {
            LOGI("*** [NextRequest] threadId=%d ***", req.threadId);

            auto execTime = session->debugger->stepForward();
            LOGI("stepForward execTime = %f", execTime);
            if (execTime < 0) {
                // QVM signaled "end of program"
                LOGI("Program finished on Next; sending TerminatedEvent and shutting down");

                // Tell VS Code that debugging is over
                dap::TerminatedEvent tev;
                session->send(tev);

                // Unblock the main loop (terminate.wait())
                terminate.fire();

                return dap::NextResponse();
            }

            if (execTime != 0) {
                session->sendOutputMessage(std::string("Step execution time: ") + std::to_string(execTime) + std::string(" s"));
            }

            return dap::NextResponse();
            });
        // The StepIn request instructs the debugger to step-in for a specific
        // thread.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_StepIn
        session->registerHandler([&](const dap::StepInRequest&) {
            LOGI("[StepInRequest]");

            // Step-in treated as step-over as there's only one stack frame.
            session->debugger->stepForward();
            return dap::StepInResponse();
            });

        // The StepOut request instructs the debugger to step-out for a specific
        // thread.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_StepOut
        session->registerHandler([&](const dap::StepOutRequest&) {
            LOGI("[StepOutRequest]");

            // Step-out is not supported as there's only one stack frame.
            return dap::StepOutResponse();
            });

        // The SetBreakpoints request instructs the debugger to clear and set a
              // number of line breakpoints for a specific source file. This example
              // debugger only exposes a single source file.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_SetBreakpoints
        session->registerHandler(
            [&](const dap::SetBreakpointsRequest& request) {
                dap::SetBreakpointsResponse response;
                LOGI("[SetBreakpointsRequest] v1 = %d v2 = %d", 
                    request.source.sourceReference.value(0), sourceReferenceId);

                auto breakpoints = request.breakpoints.value({});
                if (1) { //request.source.sourceReference.value(0) == sourceReferenceId) {
                    session->debugger->clearBreakpoints();
                    response.breakpoints.resize(breakpoints.size());
                    for (size_t i = 0; i < breakpoints.size(); i++) {
                        session->debugger->addBreakpoint(breakpoints[i].line);
                        response.breakpoints[i].verified =
                            breakpoints[i].line < session->debugger->numSourceLines;
                    }
                }
                else {
                    response.breakpoints.resize(breakpoints.size());
                }

                return response;
            });

        // The SetExceptionBreakpoints request configures the debugger's
              // handling of thrown exceptions. This example debugger does not use any
              // exceptions, so this is a no-op.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_SetExceptionBreakpoints
        session->registerHandler(
            [&](const dap::SetExceptionBreakpointsRequest&) {
                LOGI("[SetExceptionBreakpointsRequest]");

                return dap::SetExceptionBreakpointsResponse();
            });

        // The Source request retrieves the source code for a given source file.
              // This example debugger only exposes one synthetic source file.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Source
        session->registerHandler(
            [&](const dap::SourceRequest& request)
            -> dap::ResponseOrError<dap::SourceResponse> {
                LOGI("[SourceRequest]");

                if (request.source.has_value()) {
                    LOGI("source = [%s]", request.source.value().path);
                }
                
                LOGI("sourceReference = [%d]", request.sourceReference);            
                if (request.sourceReference != sourceReferenceId) {
                    return dap::Error("Unknown source reference '%d'",
                        int(request.sourceReference));
                }

                dap::SourceResponse response;
                response.content = sourceContent; // TODO: remove?
                return response;
            });

        // The Launch request is made when the client instructs the debugger
              // adapter to start the debuggee. This request contains the launch
              // arguments. This example debugger does nothing with this request.
              // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_Launch
        session->registerHandler([&](const dap::LaunchRequest& req) {
            LOGI(" ~ [LaunchRequest] [%s] [%s]", req.program.value().c_str(), req.sessionId.has_value() ? req.sessionId.value().c_str() : "" );
           
            session->currentSourceFilePath = req.program.value();

            session->setSessionId( req.sessionId.has_value() ? req.sessionId.value().c_str() : "" );
            sessions.add(session->getSessionId(), session);
            LOGI("Sessions in storage: %u", sessions.getSessionsCount());
            size_t cleaned = sessions.cleanup();
            LOGI("Cleaned sessions: %u", cleaned);
            LOGI("Sessions in storage after cleanup: %u", sessions.getSessionsCount());

            session->debugger->getQVM()->setProgramRelative(req.programRelative.value(""));
            bool isRun = req.noDebug.has_value();
            LaunchStatus status;

            // A gdb server instead of the simulator: the program runs on the executor under gdbserver and
            // QSCore passes the gdb remote protocol through one of its public ports (GdbGateway)
            if (req.gdbServer.value(false)) {
                gdbServerMode = true;
                BaseQVM* base = dynamic_cast<BaseQVM*>(session->debugger->getQVM());
                std::string projectRoot, error;
                int found = ERR_OK, port = 0;
                std::string file = base ? base->findProgramFile(req.program.value(), session->getSessionId(), status,
                    projectRoot, found) : std::string();
                if (file.empty() || found == ERR_DEMOFILE) {
                    error = "the program " + Utils::getShortName(req.program.value()) + " is not on the server";
                }
                else if (!Utils::containsQNativeCKeywords(Utils::loadFile(file))) {
                    error = "the gdb server is for C programs with QNative circuits (#include \"qarm.h\")";
                }
                else {
                    session->sendOutputMessage("Building " + Utils::getShortName(file) + " and starting it under gdbserver ...");
                    if (gdbGateway.start(&cfg, file, clientAddress, port, error) == 0) {
                        session->sendOutputMessage(gdbGateway.instructions(cfg.getGdbHost(), port,
                            Utils::getShortName(file)));
                        return dap::LaunchResponse();
                    }
                }
                session->sendOutputMessage("Error: " + error);
                LOGE("gdb server: %s", error.c_str());
                return dap::LaunchResponse();
            }
            // Launching runs a Python program on the executor first, which can take a
            // minute: report the progress so the Debug Console does not stay empty
            LaunchProgress progress([&](const std::string& text) { session->sendOutputMessage(text); },
                                    req.program.value());
            int ret = session->debugger->launch(isRun, req.program.value(), session->getSessionId(), status);
            double prepareSeconds = progress.finish();
            LOGI("QVM launch ret %d in %.1f s", ret, prepareSeconds);
            if (ret == ERR_OK || ret == ERR_DEMOFILE) {
                session->sendOutputMessage("Program prepared in " + LaunchProgress::seconds(prepareSeconds));
            }
            // QNative C: the program ran to collect its circuits; what it printed, and remarks on the circuits
            if (!status.programOutput.empty()) {
                session->sendOutputMessage("Program output:\n" + status.programOutput);
            }
            for (const std::string& note : status.notes) {
                session->sendOutputMessage("Note: " + note);
            }

            std::string msg;
            switch (ret) {
                case ERR_DEMOFILE: {
                    msg = "Using demo file to launch QVM [" + session->debugger->getQVM()->getQVMName() + "]";
                    msg += "\n" + Utils::getCpuInfoFull();
                    break;
                }
                case ERR_OK:
                {
                    msg = "Initialized QVM: [" + session->debugger->getQVM()->getQVMName() + "] at ["+ session->debugger->getQVM()->getConfig()->getNodeName() + "]\nCode type: "
                        + Utils::getCodeTypeName(status.codeType);

                    if (status.codeType == ePython) {
                        msg += std::string("\n") + "Python Framework: " + Utils::getPythonFrameworkName(status.pythonFramework);
                    }

                    msg += "\n" + Utils::getCpuInfoFull();
                    break;
                }
                default:
                    msg = "Error :" + status.errorMessage;
                
            }
            session->sendOutputMessage(msg);
            return dap::LaunchResponse();
        });


        // Handler for disconnect requests
        session->registerHandler([&](const dap::DisconnectRequest& request) {
            LOGI("[DisconnectRequest] %d", request.terminateDebuggee.value(false));

           // if (request.terminateDebuggee.value(false)) {
                terminate.fire();
           // }

        //   later
        //    sessions.remove(session->getSessionId());

            return dap::DisconnectResponse();
        });

        // The ConfigurationDone request is made by the client once all
        // configuration requests have been made. This example debugger uses
        // this request to 'start' the debugger.
        // https://microsoft.github.io/debug-adapter-protocol/specification#Requests_ConfigurationDone
        session->registerHandler([&](const dap::ConfigurationDoneRequest&) {
            LOGI("[ConfigurationDoneRequest]");

            configured.fire();
            return dap::ConfigurationDoneResponse();
        });

        // Wait for the ConfigurationDone request to be made.
        configured.wait();

        // Broadcast the existance of the single thread to the client.
        dap::ThreadEvent threadStartedEvent;
        threadStartedEvent.reason = "started";
        threadStartedEvent.threadId = threadId;
        session->send(threadStartedEvent);

        LOGI("== before debugger->pause()");
        // Start the debugger in a paused state.
        // This sends a stopped event to the client.
        // (A gdb server session has nothing to step here: it runs until the client stops it.)
        if (!gdbServerMode) {
            session->debugger->pause();
        }
        LOGI("== before terminate.wait()");

        // Block until we receive a 'terminateDebuggee' request or encounter a
        // session error.
        terminate.wait();
        gdbGateway.stop();
        LOGI("== DAP client DISCONNECTED ==");

        sessions.removeLater(session->getSessionId());
    };


    // handle modes
    if (mode == "server") {
        LOGI("Server mode");
    }
    else if (mode == "file") {
        if (fileName.empty()) {
            LOGE("Missing argument for --file");
            return 1;
        }
        runQasmFile(&cfg, fileName);
        return 0;
    }
    else if (mode == "filed") {
        if (fileName.empty()) {
            LOGE("Missing argument for --file");
            return 1;
        }
        debugQasmFile(&cfg, fileName);
        return 0;
    }
    else if (mode == "test") {
        LOGI("Test performance mode");
        std::vector<std::string> testFiles;
        int res = Utils::getFilesInFolder(testFolder, testFiles);
        if (res != 0) {
            LOGI("Can not open folder [%s] with test data", testFolder.c_str());
            return 0;
        }
        LOGI("Found %u files in test data folder", testFiles.size());

        std::map<std::string, double> results;
        for (std::string& file : testFiles) {
            double timeSec = runQasmFile(&cfg, file);
            results[file] = timeSec;
        }
        Utils::saveResultsToJson(results, outputFile);
        return 0;
    }

    // Create the network server
    auto dapServer = dap::net::Server::create();

    dapServer->start(dapHost.c_str(), DAP_SERVER_PORT, onClientConnected);
    LOGI("DAP Server started on [%s:%d]", dapHost.c_str(), DAP_SERVER_PORT);
    LOGI("CPU: [%s]", Utils::getCpuInfo().c_str());

    LOGI("Starting WS Server on [%s:%d]", wsHost.c_str(), WS_SERVER_PORT);
    wsock.start(wsHost.c_str(), WS_SERVER_PORT);
    return 0;
}