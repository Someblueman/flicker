# Optional Unix checks

Local observations on Debian 13 x86_64 Linux 6.18.64 with Python 3.12.14,
GNU nano 8.4 and procps-ng watch 4.0.4. From an installed checkout with the
environment activated:

```sh
root=$PWD
(
  export HOME="$(mktemp -d)" LC_ALL=C
  cd "$HOME" || exit 2
  flicker test --scenario "$root/examples/nano.json" -- nano --ignorercfiles --restricted
  flicker test --scenario "$root/examples/watch.json" -- watch -n 0.2 -t -x /usr/bin/printf constant
)
```

Each used 80×24, a five-second deadline, a disposable empty directory,
`TERM=xterm-256color` and no budget. The examples measure behavior without
assuming exact timing or counts on other machines.

* [nano](../examples/nano.json) waited for `GNU nano` and 250 ms of observation,
  then sent Ctrl-L (0x0c), observed 400 ms and exited the empty buffer with
  Ctrl-X (0x18). Startup and intentional refresh each included one full
  clear. The refresh recorded 2,135 writes, 1,769 unchanged and zero rapid
  candidates. Model warnings included unsupported CSI and private modes.
* [watch](../examples/watch.json) waited for `constant`, observed 250 ms,
  then sampled 1,200 ms without input before Ctrl-C (0x03). Startup included
  one clear. Steady output was genuinely silent with zero bytes and zero
  estimated refreshes. Shutdown included controls. Warnings included ignored
  OSC and unsupported CSI. In a separate trial a literal `q` did not terminate
  this version before the deadline. The checked-in Ctrl-C path exited 0.

Both completed locally with status 0. These checks are optional and excluded
from CI. The local environment has no macOS kernel or runner. The project
workflow targets macOS for the standard test suite. System command availability,
locale, ncurses and terminal settings can affect these examples.
