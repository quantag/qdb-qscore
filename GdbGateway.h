/*
 * Copyright (c) 2026 Quantag IT Solutions GmbH
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 */

#pragma once

#include <atomic>
#include <string>
#include <thread>

class ConfigLoader;

// QSCore as a gdb server for C programs with QNative circuits. The executor (the sandbox that runs
// user programs, without internet) builds the program with QNative's qarm-cc --debug and starts it
// under gdbserver; QSCore listens on a public port of its range (gdb.ports) and passes the gdb remote
// protocol through to it. Any gdb then debugs the program with "target remote <host>:<port>" (lldb:
// "gdb-remote <host>:<port>"), and QNative's commands (qstate, qstep, ...) work in it.
//
// One gateway per DAP session: start() when the session is launched with "gdbServer", stop() when it
// ends. Only the address the DAP session came from may connect (gdb.check.ip, on by default), one
// connection at a time, and the gateway closes itself after gdb.timeout seconds (900).
class GdbGateway {
public:
	GdbGateway() = default;
	~GdbGateway();

	// 0 and port set, or -1 and error set
	int start(ConfigLoader* cfg, const std::string& program, const std::string& allowedPeer,
		int& port, std::string& error);
	void stop();
	bool running() const { return listenFd >= 0; }

	// what to type in gdb and lldb to connect
	std::string instructions(const std::string& host, int port, const std::string& program) const;

private:
	void serve();
	void relay(int client);
	int askExecutor(const std::string& path, const std::string& body, std::string& answer, std::string& error);

	ConfigLoader* cfg = nullptr;
	std::string executorHost;   // where gdbserver listens (the executor's host on QSCore's network)
	std::string executorBase;   // http://executor:5000
	int executorPort = 0;
	std::string peer;
	int listenFd = -1;
	int timeoutSec = 900;
	std::string startBody;      // the request that starts the program on the executor
	std::atomic<bool> stopping{ false };
	std::thread worker;
};
