"""A simulated WiiMu-A02 Show Tree for development and CI.

It models the parts of the tree this project talks to:

* UDP lighting service (``FFAA MODE ... BB`` -> ``OK``)
* BusyBox Telnet shell with ``iwpriv``, ``iwconfig``, ``ifconfig``, ``route``,
  ``nvram_get``/``nvram_set``, ``ps`` and ``reboot``
* Ralink site survey output
* AP-client association, DHCP, and the single-radio channel switch
* NVRAM persistence across a simulated reboot, including the legacy startup
  script's unquoted expansion of saved values

Behaviour is based on the verified findings in ``docs/RESEARCH.md``. Where the
real firmware's exact output is unknown, the simulator follows the common
Ralink SDK format and the parsers are written to tolerate variations.

Run ``python -m wiimu_simulator --help`` for a standalone fake tree.
"""

from .device import SimNetwork, SimTree, pmk_hex

__all__ = ["SimNetwork", "SimTree", "pmk_hex"]
