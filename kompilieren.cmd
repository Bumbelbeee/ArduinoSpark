@echo off
setlocal
set "SPARKI_DIR=C:\Program Files (x86)\SparkiDuino"
set "TOOLCHAIN=C:\Users\mayer\Documents\Codex\2026-11-28\can\work\avr-toolchain\avr"
set "ROOT=%~dp0"
set "SKETCH_DIR=%ROOT%firmware\Sparki_Linienfolger\"
if not exist "%ROOT%build" mkdir "%ROOT%build"
"%SPARKI_DIR%\arduino-builder.exe" -compile -hardware "%SPARKI_DIR%\hardware" -tools "%SPARKI_DIR%\tools" -tools "%SPARKI_DIR%\tools-builder" -libraries "%SPARKI_DIR%\libraries" -fqbn arduino:avr:sparki -prefs "runtime.tools.avr-gcc.path=%TOOLCHAIN%" -build-path "%ROOT%build" "%SKETCH_DIR%Sparki_Linienfolger.ino"
if errorlevel 1 exit /b %errorlevel%
echo.
echo Compile erfolgreich. HEX-Datei liegt im build-Ordner.
