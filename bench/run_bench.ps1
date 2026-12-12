##
## Build and run the per-call overhead benchmark (bench/SwapOverheadBench.java) against the real
## PolicyReferenceHolder source. Needs JDK 21 and the Resilience4j 2.2.0 jars in the Maven cache
## (run `mvn -q package -DskipTests` once). Usage: powershell -File bench\run_bench.ps1
##
$base = Split-Path -Parent $PSScriptRoot
$jdk  = if ($env:JAVA_HOME) { "$env:JAVA_HOME\bin" } else { Split-Path -Parent (Get-Command java).Source }
$m2   = "$env:USERPROFILE\.m2\repository"
$cp   = @("io\github\resilience4j\resilience4j-core\2.2.0\resilience4j-core-2.2.0.jar",
          "io\github\resilience4j\resilience4j-circuitbreaker\2.2.0\resilience4j-circuitbreaker-2.2.0.jar",
          "io\github\resilience4j\resilience4j-retry\2.2.0\resilience4j-retry-2.2.0.jar",
          "io\github\resilience4j\resilience4j-bulkhead\2.2.0\resilience4j-bulkhead-2.2.0.jar",
          "org\slf4j\slf4j-api\2.0.16\slf4j-api-2.0.16.jar") | ForEach-Object { Join-Path $m2 $_ }
$out  = Join-Path $base "bench\classes"
New-Item -ItemType Directory -Force $out | Out-Null
$src  = "$base\service-a\src\main\java\com\adaptr4j\servicea\resilience"
& "$jdk\javac.exe" -d $out -cp ($cp -join ';') "$src\PolicyConfig.java" "$src\PolicyReferenceHolder.java" "$base\bench\SwapOverheadBench.java"
if ($LASTEXITCODE) { exit 1 }
foreach ($t in 1, 4) { & "$jdk\java.exe" -Xmx512m -cp ((@($out) + $cp) -join ';') SwapOverheadBench $t 2>$null }
