# QPrint

Noise-fingerprint verification for quantum cloud computing.

[![Live demo](https://img.shields.io/badge/Live%20demo-QPrint%20Lab-2fbf8a)](https://aixin007.github.io/QPrint/)
[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Aixin007/QPrint/blob/main/notebooks/QPrint.ipynb)

**Try it:** [aixin007.github.io/QPrint](https://aixin007.github.io/QPrint/) is QPrint Lab
in the browser, no install. It is the static version of the app: every result on
it was computed with this code and saved, so nothing runs on a server. To
enrol machines yourself, run the lab locally or open the Colab notebook.

When you send a job to a cloud quantum computer, you get results back with no
proof of which machine produced them, or whether it was healthy at the time.
QPrint checks that. Every quantum chip has its own pattern of errors (readout
bias, gate errors, decoherence), so a handful of small probe circuits is enough
to tell machines apart, catch a job that was quietly run somewhere else, and
notice when a machine has drifted.

## What it does

- **Enrol** - runs 7 probe circuits on each machine across several simulated
  calibration cycles and learns each machine's fingerprint.
- **Identify** - a random forest names the machine from a fresh probe run.
  Accuracy is measured on calibration cycles the model has never seen.
- **Verify** - given the machine a provider *claims* it used, returns
  verified / drifted / mismatch plus a 0-100 trust score.
- **Drift watch** - degrades a machine step by step and shows when QPrint
  flags it.
- **Real hardware** - the same probes run on IBM Kingston, Fez and Marrakesh
  through the free IBM Quantum Open plan.

The simulated machines are built from the real calibration data that ships with
Qiskit's fake backends (IBM Kingston, Fez, Marrakesh, Torino and Brisbane), plus
a noiseless simulator playing the role of a cheap substitute.

## Setup

Tested with **Python 3.13** (3.10 or newer should work). No IBM account or API key is needed to run the lab: everything runs on simulated machines. From the project folder:

```
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (macOS / Linux)
pip install -r requirements.txt
```

## Run the lab

```
python -m uvicorn app.server:app --port 8000
```

Open http://localhost:8000, go to **Enrol** and click **Enrol machines**
(about 30 seconds). Then explore Fingerprints, Verify and Drift.

Command-line alternative:

```
python scripts/enrol.py
```

## Real IBM hardware

Optional, and only needed to collect new hardware data. Results from real runs are saved in `data/hardware/` and committed, so anyone can inspect them without an account.

1. Save your API key once (typed hidden, stored in your user folder, never in
   this project):

   ```
   python scripts/connect_ibm.py
   ```

2. Dry run first. It compiles the exact job and simulates it with that
   machine's noise, so it is free:

   ```
   python scripts/run_hardware.py ibm_fez
   ```

3. Real run. One job of 7 circuits x 1024 shots takes a few seconds of quantum
   time:

   ```
   python scripts/run_hardware.py ibm_fez --real
   ```

Results are saved in `data/hardware/`. To enrol the real machines from those
files and test them on jobs the model has never seen (no IBM account needed):

```
python scripts/enrol_real.py
```

The lab's **Real hardware** screen shows the same results.

## Notebook

`notebooks/QPrint.ipynb` walks through the whole project with explanations
and plots, including the real-hardware results. Open it in Google Colab and
choose *Runtime > Run all* (about 3 to 4 minutes, no IBM account needed).

## Project layout

```
qprint/
  backends.py      device calibrations and noise models
  probes.py        the 7 probe circuits
  runner.py        runs probes on a simulated device
  features.py      counts -> 20-number fingerprint
  fingerprint.py   enrolment, classifier, drift, verification, trust
  hardware.py      runs on real IBM machines (free Open plan only)
  real.py          real-hardware enrolment, unseen-job and next-day tests
app/
  server.py        FastAPI backend
  static/          front end (HTML, CSS, JS)
scripts/           enrol, connect to IBM, hardware runs, real enrolment, Pages build
notebooks/         QPrint.ipynb, the full walkthrough
docs/              static copy of the lab, served by GitHub Pages
data/              trained model and hardware results (generated)
```

## The probes

| Probe | What it does | What it exposes |
| --- | --- | --- |
| Readout zeros / ones | prepare 0000 or 1111 and measure | readout bias per qubit |
| Bell pairs | two Bell pairs on (0,1) and (2,3) | two-qubit gate error |
| GHZ | 4-qubit GHZ state | entanglement across the chain |
| Gate echo | 8 pairs of X gates that should cancel | single-qubit error build-up |
| CZ echo | 4 pairs of CZ gates that should cancel | two-qubit error build-up |
| Fixed random | one fixed random circuit | overall noise signature |

All probes run on physical qubits 0-1-2-3, a connected chain on every device,
so each machine is always fingerprinted in the same spot.

## Limitations

- Simulated machines use one calibration snapshot each; day-to-day change is
  modelled as random jitter. Real machines drift more and in less tidy ways.
- The simulated noise model covers readout, gate and relaxation errors, not
  crosstalk.
- Fingerprints need re-enrolling after major recalibrations.

## Online version (GitHub Pages)

The `docs/` folder is a static copy of QPrint Lab. `scripts/build_pages.py`
runs the same code as the local app for every setting the screens offer
(each claimed machine against each real one, at every error level on the
slider, plus the drift curves and the real-hardware results) and saves the
answers as JSON. To rebuild it after changing the code:

```
python scripts/enrol.py
python scripts/build_pages.py
```

