/*
 * Copyright (c) 2024 Quantag IT Solutions GmbH
 *
 * This source code is licensed under the MIT license found in the
 * LICENSE file in the root directory of this source tree.
 */

#pragma once

#include <string>
#include <functional>
#include <vector>



// z = a + i*b
// TODO: use std::complex instead
struct complexNumber {
	double a;
	double b;

	complexNumber() : a(0.0), b(0.0) {}
	complexNumber(double real, double imag) : a(real), b(imag) {}

	double norm2() const {
		return a * a + b * b;
	}

	complexNumber conj() const {
		return complexNumber(a, -b);
	}

	complexNumber operator*(const complexNumber& o) const {
		return complexNumber(
			a * o.a - b * o.b,
			a * o.b + b * o.a
		);
	}

	complexNumber& operator+=(const complexNumber& o) {
		a += o.a;
		b += o.b;
		return *this;
	}
	complexNumber operator*(double s) const {
		return complexNumber(a * s, b * s);
	}

};

enum CodeFramework {
	eGeneric = 0,
	eQiskit = 1,
	eTket = 2,
	eCUDAQ = 3,
	eGuppy = 4,
	eUnknownFramework = 100
};

enum CodeType {
	ePython,
	eOpenQASM,
	eCpp,
	eUnknown,
	eQNativeC	// C with QNative circuits (qarm.h): built and run on the executor, circuits as OpenQASM
};

struct CommandResult {
	std::string output;
	int exitstatus;
};

enum class EventEnum { BreakpointHit, Stepped, Paused };
using EventHandler = std::function<void(EventEnum)>;


#define SAFE_DELETE(x)	if(x){delete x;x=0;}
#define ASSERT(x)		if(x){return x;}

struct ScriptExecResult {
	int status;
	std::string res;
	std::string err;
};

#define PYTHON_EXECUTER_ENDPONT_URL     "https://cryspprod3.quantag-it.com:444/api3/dec"
#define QUA_COMPILER_ENDPONT_URL		"https://cryspprod3.quantag-it.com:444/api4/compile"
#define QUA_EXECUTOR_ENDPONT_URL		"https://cryspprod3.quantag-it.com:444/api5/run"

struct CodeLine {
	std::string line;
	int type; // 0 = comment, 1 = info, 2 = executable
};

struct EntVar {
	std::string name;
	double value;
};


#define ERR_OK		0
#define ERR_NOFILE	1
#define ERR_DEMOFILE	2
#define ERR_PARSEERROR	3
#define ERR_RUNERROR	4

struct LaunchStatus {
	int serverFileFound;
	std::string errorMessage;

	CodeType codeType;
	CodeFramework pythonFramework;

	// QNative C: what the program printed while its circuits were collected, and remarks on them
	std::string programOutput;
	std::vector<std::string> notes;
};
