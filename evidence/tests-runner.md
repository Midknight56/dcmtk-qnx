# T2 guest runner

Copy the runner and the built test programs to the guest. Place the programs in a suite directory. Name each program `<module>_tests`. List the modules in the order they should run.

```sh
qvm ssh dcmtk-port-e-1 'cd dcmtk-port-e/base && DCMDICTPATH=dicom.dic:private.dic DCMICONVPATH=. /bin/sh ../run-tests-on-target.sh . --exhaustive ofstd oficonv dcmdata'
```

The runner starts each program in the suite directory. Stage the dictionaries and conversion data there for this command. Set any shared library search path needed by the build before calling the runner.

By default, the runner uses the regular upstream test selection. Skipped is the number of registered cases excluded from that selection. Use `--exhaustive` to include slow cases. Run counts include both passes and failures. The runner continues after a bad suite and returns exit 1 if any program is missing, any suite fails, or a count cannot be verified.

Run the fixture checks in the guest with these commands from WSL.

```sh
qvm up dcmtk-port-e-1 --mem 4G --cpus 8
qvm ssh dcmtk-port-e-1 'mkdir -p dcmtk-port-e'
qvm put dcmtk-port-e-1 scripts/run-tests-on-target.sh evidence/tests-runner-check.sh dcmtk-port-e/
qvm ssh dcmtk-port-e-1 '/bin/sh dcmtk-port-e/tests-runner-check.sh dcmtk-port-e/run-tests-on-target.sh'
qvm down dcmtk-port-e-1
```

The fixture logs are `~/build/dcmtk-qnx/port-e/tests-before.log` and `~/build/dcmtk-qnx/port-e/tests-after.log` in WSL. Copies are in `evidence/tests-before.txt` and `evidence/tests-after.txt`.

The available 11-A `oficonv` program passed all 57 cases. The log is `~/build/dcmtk-qnx/port-e/tests-oficonv.log`. A copy is in `evidence/tests-oficonv.txt`.

```sh
qvm ssh dcmtk-port-e-1 'cd dcmtk-port-e/base && DCMICONVPATH=. /bin/sh ../run-tests-on-target.sh . --exhaustive oficonv'
```

The full T2 run still needs the remaining base builds and the later module builds.
