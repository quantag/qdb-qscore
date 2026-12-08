from qiskit_ibm_runtime import QiskitRuntimeService

token1 = "c427203d4e7cd04f9de15fe696667c5b873e28c0f4fb9b25ad851819265be25987e0905242edd3de44584913ac6f87a810e5001b3405b1b924457d25f6379348"
token = "pBC6irT_rm_W1e_x04ZpTMOK1zbe_Ng67FczuNQYFxS4"
service = QiskitRuntimeService.save_account(
    token=token, # Your token is confidential.
    # Do not share your key in public code.
    instance="one", # Optionally specify the instance to use.
#    plans_preference="['plan-type1', 'plan-type2']", # Optionally set the types of plans to prioritize.  This is ignored if the instance is specified.
#    region="<region>", # Optionally set the region to prioritize. This is ignored if the instance is specified.
    name="myacc", # Optionally name this set of account credentials.
    set_as_default=True, # Optionally set these as your default credentials.
    overwrite=True
  )

 
