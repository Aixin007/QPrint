"""Save your IBM Quantum API key on this computer (one time only).

The key is typed in hidden and stored by Qiskit in your user folder, not in
this project, so it can never end up on GitHub. It is only saved after IBM
accepts it, so a bad paste can't overwrite a working key.

    python scripts/connect_ibm.py
"""

import logging
from getpass import getpass

from qiskit_ibm_runtime import QiskitRuntimeService

CHANNEL = "ibm_quantum_platform"

# Qiskit warns when it picks the free instance automatically. That is exactly
# what we want here, so keep the output readable.
logging.getLogger("qiskit_ibm_runtime").setLevel(logging.ERROR)


def main():
    token = getpass("Paste your IBM Quantum API key (input is hidden): ").strip()
    if not token:
        print("No key entered, nothing saved.")
        return

    print("Checking the key with IBM...")
    try:
        service = QiskitRuntimeService(channel=CHANNEL, token=token)
        names = sorted(b.name for b in service.backends())
    except Exception as exc:
        print("IBM did not accept this key, so nothing was saved.")
        print("Copy the key again from your saved file and retry.")
        print(f"(details: {type(exc).__name__}: {str(exc)[:200]})")
        return

    QiskitRuntimeService.save_account(
        channel=CHANNEL,
        token=token,
        set_as_default=True,
        overwrite=True,
    )
    print("Key saved. Machines you can use:", ", ".join(names))


if __name__ == "__main__":
    main()
