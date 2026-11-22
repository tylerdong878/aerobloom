#pragma once

// Sets up the pump relay with the pump off. Call it first thing in setup(), so the pump
// never runs while the rest starts up. onLevel is the pin level that switches the pump on.
void pumpBegin(int pin, int onLevel, int maxSeconds);

// Runs the pump for this many seconds, or adds them to a run already going. A run never
// goes past maxSeconds from now. A timer switches the pump off, so it stops on time even
// while the loop is busy, such as waiting on the backend.
void pumpRun(int seconds);

bool pumpRunning();
