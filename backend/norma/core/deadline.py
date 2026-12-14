"""Presupuesto_de_Tiempo de un ciclo (Req. 10.2, 7.10)."""
from __future__ import annotations

import time
from typing import Callable

MANUAL_BUDGET_S = 25.0
SCHEDULED_BUDGET_S = 120.0
BACKFILL_BUDGET_S = 600.0  # por par: ~8k tokens de salida + reintento de citas (Carga_Historica, sin Lambda)


class Deadline:
    def __init__(self, budget_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self.clock = clock
        self.started = clock()
        self.budget_s = budget_s

    def remaining(self) -> float:
        return max(0.0, self.budget_s - (self.clock() - self.started))

    def elapsed_ms(self) -> int:
        return int((self.clock() - self.started) * 1000)

    def expired(self) -> bool:
        return self.remaining() <= 0
