import subprocess

# A plain, single-line nosec that already works under Bandit's own
# (correct, unmodified) behaviour today. This is the regression
# control: our corrected resolver must keep suppressing this exactly
# as before, not just handle the new nested case.
subprocess.Popen("/bin/ls", shell=True)  # nosec B602
