OPENQASM 3;
include "stdgates.inc";
bit[2] meas;
qubit[2] q;
sx q[0];
rz(-pi) q[0];
rz(-pi/2) q[1];
sx q[1];