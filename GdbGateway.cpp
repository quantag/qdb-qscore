/*
 * Copyright (c) 2026 Quantag IT Solutions GmbH
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 */

#include "GdbGateway.h"

#include "Typedefs.h"
#include "ConfigLoader.h"
#include "Log.h"
#include "RestClient.h"

#include <algorithm>
#include <chrono>
#include <cstring>
#include <random>
#include <vector>
#include <nlohmann/json.hpp>

#if defined(_WIN32)

GdbGateway::~GdbGateway() {}
int GdbGateway::start(ConfigLoader*, const std::string&, const std::string&, int&, std::string& error) {
	error = "the gdb server is available on Linux servers only";
	return -1;
}
void GdbGateway::stop() {}
void GdbGateway::serve() {}
void GdbGateway::relay(int) {}
int GdbGateway::askExecutor(const std::string&, const std::string&, std::string&, std::string& error) {
	error = "not supported";
	return -1;
}

#else

#include <arpa/inet.h>
#include <netdb.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <poll.h>
#include <sys/socket.h>
#include <unistd.h>

namespace {

// "5560-5579" -> 5560, 5579
bool parseRange(const std::string& text, int& lo, int& hi) {
	size_t dash = text.find('-');
	try {
		lo = std::stoi(text.substr(0, dash));
		hi = dash == std::string::npos ? lo : std::stoi(text.substr(dash + 1));
	}
	catch (...) {
		return false;
	}
	return lo > 0 && hi >= lo && hi < 65536;
}

// "http://executor:5000/qnative" -> "http://executor:5000", "executor"
bool splitUrl(const std::string& url, std::string& base, std::string& host) {
	size_t scheme = url.find("://");
	if (scheme == std::string::npos) return false;
	size_t start = scheme + 3;
	size_t slash = url.find('/', start);
	base = url.substr(0, slash);
	std::string hostPort = url.substr(start, slash == std::string::npos ? std::string::npos : slash - start);
	size_t colon = hostPort.rfind(':');
	host = colon == std::string::npos ? hostPort : hostPort.substr(0, colon);
	return !host.empty();
}

int connectTo(const std::string& host, int port) {
	addrinfo hints = {};
	hints.ai_family = AF_UNSPEC;
	hints.ai_socktype = SOCK_STREAM;
	addrinfo* info = nullptr;
	if (getaddrinfo(host.c_str(), std::to_string(port).c_str(), &hints, &info) != 0 || !info) return -1;
	int fd = -1;
	for (addrinfo* a = info; a; a = a->ai_next) {
		fd = ::socket(a->ai_family, a->ai_socktype, a->ai_protocol);
		if (fd < 0) continue;
		if (::connect(fd, a->ai_addr, a->ai_addrlen) == 0) break;
		::close(fd);
		fd = -1;
	}
	freeaddrinfo(info);
	if (fd >= 0) {
		int one = 1;
		setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));   // the protocol is many tiny packets
	}
	return fd;
}

std::string peerOf(int fd) {
	sockaddr_storage peer = {};
	socklen_t len = sizeof(peer);
	if (getpeername(fd, reinterpret_cast<sockaddr*>(&peer), &len) != 0) return std::string();
	char host[INET6_ADDRSTRLEN] = "";
	if (peer.ss_family == AF_INET)
		inet_ntop(AF_INET, &reinterpret_cast<sockaddr_in*>(&peer)->sin_addr, host, sizeof(host));
	else if (peer.ss_family == AF_INET6)
		inet_ntop(AF_INET6, &reinterpret_cast<sockaddr_in6*>(&peer)->sin6_addr, host, sizeof(host));
	std::string h = host;
	if (h.rfind("::ffff:", 0) == 0) h = h.substr(7);   // an IPv4 address in an IPv6 socket
	return h;
}

}  // namespace

GdbGateway::~GdbGateway() {
	stop();
}

int GdbGateway::askExecutor(const std::string& path, const std::string& body, std::string& answer, std::string& error) {
	RestClient client((executorBase + path).c_str());
	client.setTimeout(180);
	answer = client.doPost(body, &error);
	if (answer.empty()) {
		if (error.empty()) error = "no answer from " + executorBase + path;
		return -1;
	}
	return 0;
}

int GdbGateway::start(ConfigLoader* config, const std::string& program, const std::string& allowedPeer,
	int& port, std::string& error) {
	stop();
	cfg = config;
	stopping = false;
	std::string endpoint = cfg ? cfg->getQNativeExecEndpoint() : std::string();
	if (endpoint.empty() || !splitUrl(endpoint, executorBase, executorHost)) {
		error = "the gdb server is not set up on this server (qnative.exec.endpoint in QSCore.ini)";
		return -1;
	}
	int lo = 0, hi = 0;
	if (!parseRange(cfg->getGdbPorts(), lo, hi)) {
		error = "gdb.ports in QSCore.ini: a range such as 5560-5579 expected";
		return -1;
	}
	timeoutSec = cfg->getGdbTimeout();
	peer = cfg->getGdbCheckIp() ? allowedPeer : std::string();

	// 1. the executor builds the program and starts it under gdbserver
	nlohmann::json req;
	req["path"] = program;
	req["timeout"] = timeoutSec;
	std::string answer;
	if (askExecutor("/gdbserver", req.dump(), answer, error) != 0) return -1;
	nlohmann::json j;
	try {
		j = nlohmann::json::parse(answer);
	}
	catch (...) {
		error = "the executor answered: " + answer.substr(0, 300);
		return -1;
	}
	if (j.value("status", 1) != 0) {
		error = j.value("error", std::string("the executor could not start the program"));
		return -1;
	}
	executorPort = j.value("port", 0);
	req["port"] = executorPort;

	// 2. a free port of the range, at random (another session may hold the next one)
	std::vector<int> ports;
	for (int p = lo; p <= hi; p++) ports.push_back(p);
	std::shuffle(ports.begin(), ports.end(), std::mt19937(std::random_device{}()));
	for (int p : ports) {
		int fd = ::socket(AF_INET6, SOCK_STREAM, 0);
		bool v6 = fd >= 0;
		if (!v6) fd = ::socket(AF_INET, SOCK_STREAM, 0);
		if (fd < 0) break;
		int one = 1, zero = 0;
		setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
		int ok;
		if (v6) {
			setsockopt(fd, IPPROTO_IPV6, IPV6_V6ONLY, &zero, sizeof(zero));
			sockaddr_in6 a = {};
			a.sin6_family = AF_INET6;
			a.sin6_addr = in6addr_any;
			a.sin6_port = htons(static_cast<uint16_t>(p));
			ok = ::bind(fd, reinterpret_cast<sockaddr*>(&a), sizeof(a));
		}
		else {
			sockaddr_in a = {};
			a.sin_family = AF_INET;
			a.sin_addr.s_addr = htonl(INADDR_ANY);
			a.sin_port = htons(static_cast<uint16_t>(p));
			ok = ::bind(fd, reinterpret_cast<sockaddr*>(&a), sizeof(a));
		}
		if (ok == 0 && ::listen(fd, 2) == 0) {
			listenFd = fd;
			port = p;
			break;
		}
		::close(fd);
	}
	if (listenFd < 0) {
		error = "all gdb ports (" + cfg->getGdbPorts() + ") are in use; try again later";
		std::string ignored, e;
		askExecutor("/gdbserver/stop", req.dump(), ignored, e);
		return -1;
	}
	LOGI("gdb gateway: port %d -> %s:%d for [%s], peer [%s], %d s", port, executorHost.c_str(), executorPort,
		program.c_str(), peer.c_str(), timeoutSec);
	startBody = req.dump();
	worker = std::thread([this] { serve(); });
	return 0;
}

void GdbGateway::serve() {
	auto deadline = std::chrono::steady_clock::now() + std::chrono::seconds(timeoutSec);
	while (!stopping && std::chrono::steady_clock::now() < deadline) {
		pollfd p = { listenFd, POLLIN, 0 };
		if (::poll(&p, 1, 500) <= 0) continue;
		int client = ::accept(listenFd, nullptr, nullptr);
		if (client < 0) continue;
		std::string from = peerOf(client);
		if (!peer.empty() && from != peer) {
			LOGI("gdb gateway: refused a connection from [%s] (the session is [%s])", from.c_str(), peer.c_str());
			::close(client);
			continue;
		}
		int one = 1;
		setsockopt(client, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
		LOGI("gdb gateway: gdb connected from [%s]", from.c_str());
		relay(client);
		::close(client);
		LOGI("gdb gateway: gdb disconnected");
		if (stopping) break;
		// gdbserver serves one connection: start the program again for the next one
		std::string answer, error;
		if (askExecutor("/gdbserver", startBody, answer, error) != 0) {
			LOGE("gdb gateway: cannot start the program again: %s", error.c_str());
			break;
		}
	}
	LOGI("gdb gateway: closed");
}

void GdbGateway::relay(int client) {
	int server = -1;
	for (int attempt = 0; attempt < 50 && server < 0 && !stopping; attempt++) {   // gdbserver may be starting
		server = connectTo(executorHost, executorPort);
		if (server < 0) std::this_thread::sleep_for(std::chrono::milliseconds(200));
	}
	if (server < 0) {
		LOGE("gdb gateway: cannot reach gdbserver at %s:%d", executorHost.c_str(), executorPort);
		return;
	}
	char buf[16384];
	pollfd fds[2] = { { client, POLLIN, 0 }, { server, POLLIN, 0 } };
	while (!stopping) {
		int n = ::poll(fds, 2, 500);
		if (n < 0) break;
		if (n == 0) continue;
		bool done = false;
		for (int i = 0; i < 2 && !done; i++) {
			if (!(fds[i].revents & (POLLIN | POLLHUP | POLLERR))) continue;
			ssize_t got = ::recv(fds[i].fd, buf, sizeof(buf), 0);
			if (got <= 0) { done = true; break; }
			int to = fds[1 - i].fd;
			for (ssize_t off = 0; off < got;) {
				ssize_t w = ::send(to, buf + off, static_cast<size_t>(got - off), MSG_NOSIGNAL);
				if (w <= 0) { done = true; break; }
				off += w;
			}
		}
		if (done) break;
	}
	::close(server);
}

void GdbGateway::stop() {
	stopping = true;
	if (worker.joinable()) worker.join();
	if (listenFd >= 0) {
		::close(listenFd);
		listenFd = -1;
		if (!startBody.empty()) {
			std::string answer, error;
			askExecutor("/gdbserver/stop", startBody, answer, error);
		}
	}
	startBody.clear();
}

#endif

std::string GdbGateway::instructions(const std::string& host, int port, const std::string& program) const {
	std::string where = host + ":" + std::to_string(port);
	std::string out;
	out += "gdb server for " + program + " is ready at " + where + "\n";
	out += "  gdb:   gdb -ex \"target remote " + where + "\"\n";
	out += "  lldb:  lldb -o \"gdb-remote " + where + "\"\n";
	out += "QNative's commands (qbreak, qstate, qstep, ...): \"source <QNative>/share/qarm/debug/qnative_debug.py\" in gdb "
		"(lldb: command script import), then qbreak and continue. gdb reads the program from the server.\n";
	out += "Only this computer's address may connect; the server stays open while this session runs (stop it to close).";
	return out;
}
