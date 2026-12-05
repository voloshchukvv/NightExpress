# Debugging

Debugging stops the program on a line of your choice so you can see what is going on: where it is, what the variables hold, and walk on step by step. It works only through an [ST-Link](help:stlink).

## Starting

1. Click left of a line number in the editor (or press **F9** on the cursor's line): a red dot appears, a **breakpoint**.
2. Press **F5** or the bug button in the toolbar.
3. NightExpress builds the program, checks the chip, writes the program and starts it. The program stops at the first breakpoint; without breakpoints, at the start of `main`.

## At a stop

- The editor highlights the line that is **about to run**.
- The **Debug** tab at the bottom: the **call stack** on the left (which function called which), the **variables** on the right: locals (Variables), the core's registers (Registers) and globals (Static). Variables with fields open up.
- [RTT](help:logs) output keeps coming during debugging.

## Keys

| Key | Action |
|---|---|
| F5 | continue to the next breakpoint |
| F6 | pause: stop the program where it is |
| F10 | step over the line (functions in it run in full) |
| F11 | step into a function |
| <kbd>Shift+F11</kbd> | step out of the current function |
| <kbd>Shift+F5</kbd> | stop debugging: the program keeps running on the board |

The same buttons replace "Build" and "Build and flash" in the toolbar.

## Things to know

- **A breakpoint "moves" to another line.** The compiler optimises the code, and not every line can hold a stop. The breakpoint then goes to the next line that can.
- **"optimized out".** After optimisation some variables live only in registers or vanish. The **dev** profile has fewer of them than **release**.
- **Stepping over a long delay** (`cortex_m::asm::delay`) may take long: probe-rs then halts the core by force and says so in the log.
- Breakpoints are kept with the project and move with the code when you add lines above them.
- While debugging, the ST-Link is busy: "Build and flash" ends the session first.
