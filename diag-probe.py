import subprocess, sys
print("== kicad-cli version:", subprocess.run(["kicad-cli", "version"], capture_output=True, text=True).stdout.strip())
for target in ["examples/fast-test/fast-test.kicad_sch", "examples/fast-test/fast-test.kicad_pcb"]:
    r = subprocess.run(["kicad-cli", "sch" if target.endswith("sch") else "pcb", "export", "netlist" if target.endswith("sch") else "ipc-d-356", "--output", "/tmp/diag-out.net", target] if target.endswith("sch") else ["kicad-cli", "pcb", "export", "ipc-d-356", "--output", "/tmp/diag-out.ipc", target], capture_output=True, text=True)
    print(f"== {target}: exit={r.returncode}")
    print("stdout:", r.stdout[:500])
    print("stderr:", r.stderr[:1500])
