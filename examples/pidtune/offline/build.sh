#!/bin/sh
# offline/build.sh: wrap the Program bodies into offline classes and compile the bench (build/ is scratch)
cd "$(dirname "$0")" && mkdir -p build && P=../programs
{ echo 'public class OffTuner extends Prog {'; cat io_offline.java $P/TuneCore.java $P/PidTune.java; echo '}'; } > build/OffTuner.java
{ echo 'public class OffFopdt extends Prog {'; cat $P/Fopdt.java; echo '}'; } > build/OffFopdt.java
{ echo 'public class OffRec extends Prog {'; cat $P/Rec.java; echo '}'; } > build/OffRec.java
cp Prog.java Bench.java build/ && cd build && javac -nowarn -d . *.java
