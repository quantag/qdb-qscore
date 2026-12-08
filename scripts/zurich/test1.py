import laboneq.openqasm3.openqasm3_importer


exeriment = openqasm3_importer.exp_from_qasm(program, qubits, gate_store)

compiled_experiment = session.compile(experiment);

OutputData outputData = laboneq.simulator.output_simulator(compiled_experiment);


